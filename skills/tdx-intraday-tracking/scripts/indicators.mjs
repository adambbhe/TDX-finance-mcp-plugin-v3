#!/usr/bin/env node
/**
 * tdx-intraday-tracking · 单股盘中跟踪指标计算
 *
 * 输入（二选一）：
 *   node indicators.mjs <kline.json|kline.txt>   # 文件，可为 tdx_kline 原始返回文本
 *   type kline.txt | node indicators.mjs          # stdin
 *
 * 兼容的 JSON 形态：
 *   1) tdx_kline 响应：{ ListItem: [ { Item: [date, second, open, high, low, close, amount, volInStock, volume, ...] } ] }
 *   2) 直接数组：[ { date, open, high, low, close, volume }, ... ]（旧→新）
 *
 * 输出（JSON）：lastDate/close、MA5/10/20/60、MACD(12,26,9)、KDJ(9,3,3)、
 *              OBV 与 OBV20/OBV60 净变化（海峡体系口径）、四象限、近60日均量与量比、近6日收盘。
 *
 * 盘中用法：tdx_kline 日K最后一根即当日实时 bar；如需以最新 quotes 修正，
 *           调用方可在传入前替换最后一根的 close/volume，输出结果按“盘中估算”解读。
 */
import { readFileSync } from "node:fs";

function readInput() {
  const file = process.argv[2];
  if (file) return readFileSync(file, "utf8");
  // stdin
  try { return readFileSync(0, "utf8"); } catch { return ""; }
}

function parseJsonObject(s) {
  // 在文本中定位第一个平衡的顶层 {...}（跳过字符串/转义）
  const start = s.indexOf("{");
  if (start < 0) return null;
  let depth = 0, inStr = false, esc = false;
  for (let i = start; i < s.length; i++) {
    const ch = s[i];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') inStr = true;
    else if (ch === "{") depth++;
    else if (ch === "}") { depth--; if (depth === 0) return JSON.parse(s.slice(start, i + 1)); }
  }
  return null;
}

function extractJson(raw) {
  const s = raw.trim();
  if (!s) throw new Error("输入为空：请通过文件参数或 stdin 传入 tdx_kline 返回内容");
  // 1) 直接是 JSON
  try { return JSON.parse(s); } catch {}
  // 2) MCP 信封 [{"type":"text","text":"..."}]：先解外层，取 text，再解内层 JSON
  const envStart = s.indexOf('[{"type":"text"');
  if (envStart >= 0) {
    try {
      const arr = JSON.parse(s.slice(envStart, s.lastIndexOf("]") + 1));
      const inner = Array.isArray(arr) ? arr.map((x) => x?.text).filter(Boolean).join("\n") : "";
      if (inner) {
        try { return JSON.parse(inner); } catch {}
        const obj = parseJsonObject(inner);
        if (obj) return obj;
      }
    } catch {}
  }
  // 3) 文本中直接嵌入 K 线 JSON 对象
  const obj = parseJsonObject(s);
  if (obj) return obj;
  throw new Error("无法从输入中解析 JSON，请确认传入的是 tdx_kline 返回文本");
}

function normalize(parsed) {
  let bars;
  if (Array.isArray(parsed?.ListItem)) {
    bars = parsed.ListItem.map((x) => {
      const it = x.Item ?? x;
      return { date: String(it[0]), open: +it[2], high: +it[3], low: +it[4], close: +it[5], amount: +it[6], volume: +it[8] };
    });
  } else if (Array.isArray(parsed)) {
    bars = parsed.map((b) => ({
      date: String(b.date ?? b.Data ?? b[0]),
      open: +(b.open ?? b.Open ?? b[2]),
      high: +(b.high ?? b.High ?? b[3]),
      low: +(b.low ?? b.Low ?? b[4]),
      close: +(b.close ?? b.Close ?? b[5]),
      amount: +(b.amount ?? b.Amount ?? b[6] ?? 0),
      volume: +(b.volume ?? b.Volume ?? b[8] ?? 0),
    }));
  } else {
    throw new Error("未识别的 K 线结构：需要 {ListItem:[{Item:[...]}]} 或条形数组");
  }
  bars = bars.filter((b) => Number.isFinite(b.close) && Number.isFinite(b.volume));
  // 统一按日期升序（旧→新）
  bars.sort((a, b) => a.date.localeCompare(b.date));
  if (bars.length < 2) throw new Error("有效 K 线不足 2 根，无法计算指标");
  return bars;
}

const ma = (arr, p) => arr.map((_, i) => {
  if (i < p - 1) return null;
  let s = 0;
  for (let j = 0; j < p; j++) s += arr[i - j];
  return s / p;
});

function ema(arr, p) {
  const k = 2 / (p + 1);
  const out = [arr[0]];
  for (let i = 1; i < arr.length; i++) out[i] = (arr[i] - out[i - 1]) * k + out[i - 1];
  return out;
}

function kdj(bars, period = 9) {
  const K = [], D = [], J = [];
  let pk = 50, pd = 50;
  for (let i = 0; i < bars.length; i++) {
    if (i < period - 1) { K.push(null); D.push(null); J.push(null); continue; }
    let hh = -Infinity, ll = Infinity;
    for (let j = 0; j < period; j++) { hh = Math.max(hh, bars[i - j].high); ll = Math.min(ll, bars[i - j].low); }
    const rsv = hh === ll ? 50 : ((bars[i].close - ll) / (hh - ll)) * 100;
    const k = (2 / 3) * pk + (1 / 3) * rsv;
    const d = (2 / 3) * pd + (1 / 3) * k;
    pk = k; pd = d;
    K.push(k); D.push(d); J.push(3 * k - 2 * d);
  }
  return { K, D, J };
}

function buildObv(bars) {
  const obv = [0];
  for (let i = 1; i < bars.length; i++) {
    const d = bars[i].close - bars[i - 1].close;
    obv[i] = obv[i - 1] + (d > 0 ? bars[i].volume : d < 0 ? -bars[i].volume : 0);
  }
  return obv;
}

// 海峡体系口径：近 n 日（含当日）OBV 净变化
function obvNetChange(bars, n) {
  let s = 0;
  const start = Math.max(1, bars.length - n);
  for (let i = start; i < bars.length; i++) {
    const d = bars[i].close - bars[i - 1].close;
    s += d > 0 ? bars[i].volume : d < 0 ? -bars[i].volume : 0;
  }
  return s;
}

function quadrant(close, ma60, obv20) {
  const above = close > ma60;
  if (above && obv20 > 0) return { id: "A", name: "头等马", emoji: "🟢", rule: "价格>MA60 且 OBV20>0", action: "强者恒强，持仓/回踩加仓，止损 MA20×0.97" };
  if (!above && obv20 > 0) return { id: "B", name: "黑马", emoji: "🟣", rule: "价格≤MA60 且 OBV20>0", action: "蓄势待发，等放量突破 MA60 确认" };
  if (above && obv20 <= 0) return { id: "C", name: "谨慎", emoji: "🟡", rule: "价格>MA60 且 OBV20≤0", action: "量价背离，反弹至均线压力减仓" };
  return { id: "D", name: "回避", emoji: "🔴", rule: "价格≤MA60 且 OBV20≤0", action: "弱势未止，观望；OBV60 转负则中期量能亦转空" };
}

function run(bars) {
  const closes = bars.map((b) => b.close);
  const n = bars.length - 1;
  const ma5 = ma(closes, 5), ma10 = ma(closes, 10), ma20 = ma(closes, 20), ma60 = ma(closes, 60);
  const ema12 = ema(closes, 12), ema26 = ema(closes, 26);
  const dif = ema12.map((v, i) => v - ema26[i]);
  const dea = ema(dif, 9);
  const macdBar = dif.map((v, i) => (v - dea[i]) * 2);
  const { K, D, J } = kdj(bars);
  const obv = buildObv(bars);
  const obv20 = obvNetChange(bars, 20);
  const obv60 = obvNetChange(bars, 60);
  const vol60 = closes.length >= 60 ? bars.slice(-60).reduce((a, b) => a + b.volume, 0) / 60 : null;
  const f = (v, d = 3) => (v === null || v === undefined || Number.isNaN(v)) ? null : Number(v.toFixed(d));
  const q = quadrant(closes[n], ma60[n] ?? -Infinity, obv20);
  return {
    bars: bars.length,
    lastDate: bars[n].date,
    close: closes[n],
    ma: { ma5: f(ma5[n]), ma10: f(ma10[n]), ma20: f(ma20[n]), ma60: f(ma60[n]) },
    maAlignment: ma60[n] == null ? "样本不足60日" :
      closes[n] > ma5[n] && ma5[n] > ma10[n] && ma10[n] > ma20[n] && ma20[n] > ma60[n] ? "多头排列" :
      closes[n] < ma5[n] && ma5[n] < ma10[n] && ma10[n] < ma20[n] && ma20[n] < ma60[n] ? "空头排列" : "交织震荡",
    macd: { dif: f(dif[n], 4), dea: f(dea[n], 4), bar: f(macdBar[n], 4), belowZero: dif[n] < 0, greenBar: macdBar[n] < 0 },
    kdj: { k: f(K[n], 2), d: f(D[n], 2), j: f(J[n], 2) },
    obv: {
      level: Math.round(obv[n]),
      net20: Math.round(obv20),
      net60: Math.round(obv60),
      net20Positive: obv20 > 0,
      net60Positive: obv60 > 0,
      note: "net20/net60 为近20/60日（含当日）±成交量之和，单位与输入 volume 一致（tdx_kline 为股，/1e8 得亿股、/1e6 得百万股）",
    },
    volume: {
      today: Math.round(bars[n].volume),
      avg60: vol60 == null ? null : Math.round(vol60),
      ratioVsAvg60: vol60 == null ? null : f(bars[n].volume / vol60, 2),
      note: "盘中当日 bar 为累计量；半日量/60日均量<0.5 通常视为缩量",
    },
    quadrant: q,
    recent6: bars.slice(-6).map((b) => ({ date: b.date, close: b.close, volume: Math.round(b.volume) })),
  };
}

const out = run(normalize(extractJson(readInput())));
process.stdout.write(JSON.stringify(out, null, 2) + "\n");
