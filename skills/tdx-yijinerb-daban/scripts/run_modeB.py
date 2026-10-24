# -*- coding: utf-8 -*-
"""一进二打板 · 模式B（次日 9:25-9:29 竞价定夺）· 本地通道版
运行：py -3.13 run_modeB.py [--pool=modeA-pool.json] [--top=10]
⚠️ 必须在交易日 9:25-9:29 竞价窗口运行：此时快照 Now=竞价撮合价、Volume=竞价量。
本地通道：量比字段缺失 → 竞价评分量比项自动跳过（满分 70），排序依然有效。"""
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import (BID_COLS, GATE_DT, GATE_POOL_GAP, auction_score, cluster_position, csv_esc, regime_gate,
                     tradable_b)
import common

POOLF = "modeA-pool.json"
TOP = 10
for a in sys.argv[1:]:
    if a.startswith("--pool="):
        POOLF = a.split("=", 1)[1]
    elif a.startswith("--top="):
        TOP = int(a.split("=", 1)[1])

HIST = None


def ensure_hist(date_key):
    global HIST
    d = os.path.join("history", date_key)
    try:
        os.makedirs(d, exist_ok=True)
        HIST = d
    except OSError as e:
        print(f"建档失败: {e}")


def write_both(name, content):
    with open(name, "w", encoding="utf-8") as f:
        f.write(content)
    if HIST:
        try:
            with open(os.path.join(HIST, name), "w", encoding="utf-8") as f:
                f.write(content)
        except OSError:
            pass


def market_gate(pool_data, quotes):
    """两层闸门（v3.3.3）：盘后跌停家数（来自模式A pool meta）+ 竞价监测池平均高开。
    旧版 9:25 跑 B007 数涨停已移除：竞价时只有一字板触及涨停，计数无意义；且「涨停<40 停做」回测无效。"""
    sh = common.fetch_index_quote("000001.SH")
    sz = common.fetch_index_quote("399001.SZ")
    cy = common.fetch_index_quote("399006.SZ")
    rg = pool_data.get("regime") or {}
    gaps = [q["openPct"] for q in quotes.values() if q.get("ok") and q.get("openPct") is not None]
    pool_gap = sum(gaps) / len(gaps) if gaps else None
    gate = regime_gate(rg.get("dtCount"), pool_gap)
    regime = "停做" if gate["stop"] else ("可做" if len(gate["checked"]) == 2 else "可做(闸门不完整)")
    return {"sh": sh, "sz": sz, "cy": cy, "ztCount": rg.get("ztCount"), "dtCount": rg.get("dtCount"),
            "poolGap": pool_gap, "gapN": len(gaps), "gate": gate, "regime": regime}


def main():
    common.init_tq()
    try:
        with open(POOLF, encoding="utf-8") as f:
            pool_data = json.load(f)
    except OSError:
        print(f"读不到 {POOLF}，请先跑模式A 生成。")
        sys.exit(1)
    pool = pool_data.get("pool") or []

    out = ["# 一进二 模式B 竞价定夺（本地通道）",
           f"监测池来自 {POOLF}（首板数据日 {pool_data.get('date') or '?'}）　运行 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"]

    quotes = {s["code"]: common.fetch_bid_quote(common.full_code(s["code"], s.get("setcode"))) for s in pool}
    g = market_gate(pool_data, quotes)
    # 竞价日 = 最近交易日（竞价窗口内即当日）
    date_key = common.trading_date_key() or datetime.now().strftime("%Y%m%d")
    now = datetime.now()
    in_window = (date_key == now.strftime("%Y%m%d") and "0925" <= now.strftime("%H%M") <= "0929")
    if in_window:
        ensure_hist(date_key)
    else:
        out.append("> ⚠️ **非竞价窗口运行**（需交易日 9:25-9:29）：个股高开/委比为当前快照而非竞价口径，结果仅供演练；"
                   "本次**不归档** history/，避免污染竞价样本。闸门的池均高开用开盘价，口径不受影响。\n")
    na = lambda v, fmt: "N/A" if v is None else fmt.format(v)
    out.append("## 市场环境闸门（竞价日 %s%s）" % (date_key, f"，归档 history/{date_key}/" if in_window else "，未归档"))
    out.append(f"- ① 盘后（首板日 {pool_data.get('date') or '?'}）：跌停 **{na(g['dtCount'], '{}')}** 家（≥{GATE_DT} 停做）；"
               f"涨停 {na(g['ztCount'], '{}')} 家（仅参考）")
    out.append(f"- ② 竞价：监测池 {g['gapN']} 只平均高开 **{na(g['poolGap'], '{:.2f}')}%**（≤{GATE_POOL_GAP}% 停做）")
    if g["sh"].get("kaiPct") is not None:
        out.append(f"- 指数竞价：上证 {g['sh']['kaiPct']:.2f}%、深成 {g['sz']['kaiPct'] or 0:.2f}%、创业板 {g['cy']['kaiPct'] or 0:.2f}%")
    out.append(f"- 结论：**{g['regime']}**" + (f"（缺 {', '.join({'dt', 'gap'} - set(g['gate']['checked']))}）"
                                              if g["regime"] == "可做(闸门不完整)" else ""))
    if g["gate"]["stop"]:
        out.append(f"\n> ⛔ {'；'.join(g['gate']['reasons'])} → **今日停做一进二**，建议空仓或仅观察。"
                   "\n> （回测：触发闸门的日子次日大面率约为放行日的 1.7 倍，扫板逐笔收益约 −1.0% vs +0.1%）")
        return finish(out)

    rows = []
    for s in pool:
        q = quotes[s["code"]]
        aud = auction_score(q)
        base = round(0.45 * (s.get("qualityScore") or 0) + 0.45 * aud["score"])
        rows.append({**s, "q": q, "auction": aud["score"], "auctionNotes": aud["notes"],
                     "tradable": tradable_b(q), "base": base})

    cluster_position(rows)   # 用 pool 里的 theme（概念近似）聚类
    for r in rows:
        r["final"] = min(100, r["base"] + r["posBonus"])

    playable = sorted([r for r in rows if str(r["tradable"]).startswith("可参与")], key=lambda r: -r["final"])
    monitor = sorted([r for r in rows if not str(r["tradable"]).startswith("可参与")], key=lambda r: -r["final"])
    top_code = playable[0]["code"] if playable else None

    write_both("modeB-data.json", json.dumps({
        "date": date_key, "poolDate": pool_data.get("date"), "regime": g["regime"], "ztCount": g["ztCount"],
        "rows": [{k: r.get(k) for k in ["code", "name", "setcode", "qualityScore", "auction", "base",
                                        "posBonus", "final", "hotTheme", "position", "tradable"]}
                 | {"kaiPct": r["q"].get("kaiPct"), "lb": r["q"].get("lb"), "wtb": r["q"].get("wtb"),
                    "ztPrice": r["q"].get("ztPrice"), "now": r["q"].get("now"), "close": r["q"].get("close"),
                    "selected": r["code"] == top_code} for r in rows]}, ensure_ascii=False, indent=2))

    bid_rows = [{"bidDay": date_key, "poolDate": pool_data.get("date"), "regime": g["regime"], "ztCount": g["ztCount"],
                 "code": r["code"], "name": r["name"], "setcode": r["setcode"],
                 "kaiPct": r["q"].get("kaiPct"), "lb": r["q"].get("lb"), "wtb": r["q"].get("wtb"),
                 "ztPrice": r["q"].get("ztPrice"), "now": r["q"].get("now"), "close": r["q"].get("close"),
                 "qualityScore": r.get("qualityScore"), "auction": r["auction"], "base": r["base"],
                 "posBonus": r["posBonus"], "final": r["final"], "hotTheme": r.get("hotTheme"),
                 "position": r.get("position"), "tradable": r["tradable"], "selected": r["code"] == top_code}
                for r in rows]
    write_both("modeB-features.csv",
               "﻿" + ",".join(BID_COLS) + "\n" +
               "\n".join(",".join(csv_esc(x.get(c)) for c in BID_COLS) for x in bid_rows) + "\n")

    out.append(f"\n## 可参与候选（按综合分，{min(TOP, len(playable))}/{len(playable)}）\n")
    out.append("| 代码 | 名称 | 高开% | 量比 | 委比 | 题材身位 | 质量分 | 竞价分 | 综合 | 可成交性 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in playable[:TOP]:
        q = r["q"]
        out.append(f"| {r['code']} | {r['name']} | {q['kaiPct'] and round(q['kaiPct'],1)} "
                   f"| {q['lb'] and round(q['lb'],1)} | {q['wtb'] and round(q['wtb'])} "
                   f"| {r.get('hotTheme')}/{r.get('position')} | {r.get('qualityScore')} | {r['auction']} | {r['final']} | {r['tradable']} |")

    if playable:
        top = playable[0]
        out.append(f"\n### 首选一进二标的：{top['code']} {top['name']}（综合 {top['final']}）")
        out.append(f"- 竞价：{'、'.join(top['auctionNotes'])}（量比本地通道不可得，竞价满分 70）")
        out.append(f"- 板块：{top.get('hotTheme')} 题材，身位 **{top.get('position')}**（同题材 {top.get('themeCount')} 只）")
        out.append(f"- 封板质量(昨日)：{top.get('qualityScore')} 分；封流比 {(top['fengLiu'] * 100):.2f}%" if top.get("fengLiu") is not None
                   else f"- 封板质量(昨日)：{top.get('qualityScore')} 分；封流比 N/A")
        out.append(f"- 开板 {top.get('openCnt') or 0} 次")
        out.append("- 操作：竞价临近涨停扫板，单票 12%，单日仅此 1 只。**A股 T+1**：当日买入不可当日卖，故当日只判「买不买」——"
                   "竞价走弱/炸板则弃打或撤未成交单；一旦成交强制持有过夜，止损/止盈在次日（T+2）开盘或竞价执行"
                   "（低开跌破成本约 -3%~-5% 或走弱则止损）。")
    else:
        out.append("\n> 监测池中无\"可参与\"标的（多为顶一字买不进或高开不足）。")

    out.append("\n## 仅监测（买不进/弃）")
    for r in monitor[:TOP]:
        q = r["q"]
        out.append(f"- {r['code']} {r['name']}：{r['tradable']}（高开 {q['kaiPct'] and round(q['kaiPct'],1)}%、"
                   f"{r.get('hotTheme')}/{r.get('position')}）")
    finish(out)


def finish(lines):
    md = "\n".join(lines) + "\n"
    write_both("modeB-result.md", md)
    print(md)
    print(f"\n[已写出] modeB-result.md / modeB-data.json / modeB-features.csv（UTF-8）"
          f"{f'，并归档至 {HIST}/' if HIST else ''}")


if __name__ == "__main__":
    main()
