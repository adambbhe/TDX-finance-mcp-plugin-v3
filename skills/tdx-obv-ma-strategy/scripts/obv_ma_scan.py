"""OBV + MA 量价共振扫描器。

直接 import tqcenter 跟本地通达信终端对话，绕过 MCP，所以全市场扫描不消耗
对话上下文。要求：终端已启动，且 TQ 插件路径可用。

用法:
    py -3.13 obv_ma_scan.py --universe 23 --top 30
    py -3.13 obv_ma_scan.py --codes 600674.SH,600519.SH --json
    py -3.13 obv_ma_scan.py --universe 5 --min-score 75 --out D:\\tmp\\scan.csv
    py -3.13 obv_ma_scan.py --codes 881380.SH,881459.SH --sector   # 板块指数模式
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

TQ_PATH = os.environ.get("TDX_TQ_PATH", r"D:\new_tdx_mock\PYPlugins\sys")

# tqcenter 内部 print 带 emoji，GBK stdout 下会 UnicodeEncodeError 直接崩，必须先换掉
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def _connect():
    if TQ_PATH not in sys.path:
        sys.path.insert(0, TQ_PATH)
    from tqcenter import tq  # type: ignore[import-not-found]

    tq.initialize(__file__)
    return tq


def _vals(line):
    """把 formula 返回的一条线转成 float 列表，按时间正序，脏值记 None。"""
    out = []
    for item in line or []:
        raw = item.get("Value") if isinstance(item, dict) else item
        try:
            out.append(float(raw))
        except (TypeError, ValueError):
            out.append(None)
    return out


def _at(seq, back):
    """倒数第 back+1 个值（back=0 是最新），不够长返回 None。"""
    if not seq or len(seq) <= back:
        return None
    return seq[-1 - back]


# ---------------------------------------------------------------- 评分

def score_one(code, close, ma, obv, maobv, volume=None, amount=None, sector=False):
    """按 OBV+MA 共振 rubric 打分。close / obv 为正序序列，volume 单位股、amount 单位万元。

    sector=True 用于板块指数(881xxx)：公式引擎对板块指数的 OBV 与 get_market_data 的
    Volume 同单位（实测 881386 的 |ΔOBV| 27,312,320 ≈ Volume 27,312,324），avg_v 不做
    ÷100 换算，否则 dd 虚胖 100 倍、量能退潮惩罚大面积误伤（2026-10-10 实测 128 个
    行业板块中招）。"""
    c = _at(close, 0)
    ma5, ma10, ma20, ma60 = (ma.get(k) for k in (5, 10, 20, 60))
    obv_clean = [v for v in obv if v is not None]
    if c is None or not ma20 or len(obv_clean) < 20 or len(close) < 20:
        return None

    # ---- 价格维 0~50
    price = 0.0
    align = 0
    if ma5 and ma10 and ma5 > ma10:
        align += 5
    if ma10 and ma20 and ma10 > ma20:
        align += 5
    if ma20 and ma60 and ma20 > ma60:
        align += 5
    price += align
    if ma5 and c > ma5:
        price += 5
    if c > ma20:
        price += 10
    ma20_prev = _at(ma.get("ma20_hist") or [], 5)
    ma20_rising = ma20_prev is not None and ma20 > ma20_prev
    if ma20_rising:
        price += 10
    bias = c / ma20 - 1
    if 0 <= bias <= 0.08:
        price += 10
    elif 0.08 < bias <= 0.15:
        price += 6
    elif bias < 0:
        price += 4

    # ---- 量能维 0~50
    ob = _at(obv_clean, 0)
    obm = _at(maobv, 0)
    vol = 0.0
    obv_above = obm is not None and ob > obm
    if obv_above:
        vol += 18
    ob5, ob10 = _at(obv_clean, 5), _at(obv_clean, 10)
    obv_up5 = ob5 is not None and ob > ob5
    if obv_up5:
        vol += 12
    if ob10 is not None and ob > ob10:
        vol += 8

    win = obv_clean[-60:]
    hi, lo = max(win), min(win)
    pos = (ob - lo) / (hi - lo) * 100 if hi > lo else 50.0
    vol += 12 if pos >= 80 else 7 if pos >= 50 else 3 if pos >= 30 else 0

    c20 = [v for v in close[-20:] if v is not None]
    o20 = obv_clean[-20:]
    obv_nh20 = ob >= max(o20)
    top_div = bool(c20) and c >= max(c20) * 0.995 and ob < max(o20)
    bot_div = bool(c20) and c <= min(c20) * 1.005 and ob > min(o20)

    # OBV 高点回撤：资金已从自己的 20 日峰值退出多少「天的量」。
    # 只在价格还没跟着跌下来时惩罚（距 20 日高 <10%）——那才是「钱走了价没走」的缺口；
    # 价格已经崩过的票不罚，否则会把模式三的底背离吸筹信号一起打死。
    # OBV 单位手、get_market_data 的 Volume 单位股，A 股 1 手=100 股。
    v20 = [x for x in (volume or [])[-20:] if x]
    # 个股：公式 OBV 单位手、Volume 单位股，÷100 对齐；板块指数两者同单位，不能除
    avg_v = (sum(v20) / len(v20)) if v20 else 0.0
    if not sector:
        avg_v /= 100.0
    a20 = [x for x in (amount or [])[-20:] if x]
    amt20 = (sum(a20) / len(a20) / 1e4) if a20 else 0.0   # 万元 -> 亿元
    dd_ratio = (max(o20) - ob) / avg_v if avg_v > 0 else 0.0
    near_high = bool(c20) and c >= max(c20) * 0.90
    # 档位按全A分位标定（2026-09-21，5549 只）：中位 1.8 天量属常态噪音不罚；
    # 3.0≈P70  4.0≈P83  5.0≈P92，只罚尾部约 25%，满罚约 7%。
    # 底背离豁免：bot_div 是「价在低位、OBV 不跟着新低」，和本项要抓的
    # 「钱走了价没走」方向相反。近高位门槛在窄幅震荡票上挡不住（20 日振幅 <11% 时
    # 既可能贴 20 日低、又在 20 日高的 90% 以内），实测打死过 4 只模式三信号，故显式豁免。
    dd_pen = 0.0
    if near_high and dd_ratio > 3 and not bot_div:
        dd_pen = -5 if dd_ratio <= 4 else -10 if dd_ratio <= 5 else -15

    # 顶背离与高点回撤都是「量跟不上价」，可以叠加但封顶 −20，避免罚到失真
    penalty = max(-20.0, (-15.0 if top_div else 0.0) + dd_pen)
    vol += penalty
    if bot_div:
        vol += 8
    vol = max(0.0, min(50.0, vol))

    total = max(0.0, min(100.0, price + vol))
    # 象限由两个维度分数各自过半（>=25/50）决定，和分数表保持一致
    price_strong = price >= 25
    vol_strong = vol >= 25
    quadrant = (
        "双多共振" if price_strong and vol_strong
        else "价强量弱" if price_strong
        else "价弱量强" if vol_strong
        else "量价双空"
    )
    rating = (
        "强共振" if total >= 80 else "偏多" if total >= 65
        else "中性" if total >= 45 else "偏空" if total >= 25 else "双空"
    )
    return {
        "code": code, "close": round(c, 3), "score": round(total, 1),
        "price_score": round(price, 1), "vol_score": round(vol, 1),
        "quadrant": quadrant, "rating": rating,
        "ma5": ma5, "ma10": ma10, "ma20": ma20, "ma60": ma60,
        "bias20_pct": round(bias * 100, 2), "obv_pos_pct": round(pos, 1),
        "obv_above_ma": obv_above, "obv_up_5d": obv_up5, "obv_nh20": obv_nh20,
        "obv_dd_days": round(dd_ratio, 2), "dd_penalty": dd_pen,
        "top_div": top_div, "bot_div": bot_div,
        "ma_align": align, "amt20_yi": round(amt20, 2),
    }


# ---------------------------------------------------------------- 云端通道

_CLOUD_ENDPOINT = "http://tdxhub.icfqs.com:7615/TQLEX"


def _cloud_token():
    for key in ("TDX_API_TOKEN", "TDX_API_KEY"):
        v = os.environ.get(key)
        if v:
            return v
    here = os.path.dirname(os.path.abspath(__file__))
    for start in (os.getcwd(), here):
        cand = start
        for _ in range(7):
            p = os.path.join(cand, ".mcp.json")
            try:
                tok = (json.load(open(p, encoding="utf-8")).get("mcpServers", {})
                          .get("tdx-finance-mcp", {}).get("env", {}).get("TDX_API_TOKEN"))
                if tok:
                    return tok
            except Exception:
                pass
            cand = os.path.join(cand, "..")
    raise SystemExit("[cloud] 未找到 TDX_API_TOKEN/TDX_API_KEY（环境变量或 .mcp.json）")


def _cloud_post(token, entry, body):
    req = urllib.request.Request(
        f"{_CLOUD_ENDPOINT}?Entry={entry}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "token": token},
        method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def _sma(seq, n, back=0):
    """倒数第 back+1 个简单均线值；样本不足返回 None。"""
    seq = seq[: len(seq) - back] if back else seq
    win = [x for x in seq[-n:] if x is not None]
    return sum(win) / len(win) if len(win) == n else None


def _sma_series(seq, n):
    out = []
    for i in range(len(seq)):
        out.append(sum(seq[i - n + 1:i + 1]) / n if i >= n - 1 else None)
    return out


def _obv_series(closes, vols):
    """标准 OBV：收盘涨加量、跌减量、平不变。首根记首日量。与 PBFXT Volume 同单位。"""
    out, run = [], 0.0
    for i, v in enumerate(vols):
        run += v if i == 0 else (v if closes[i] > closes[i - 1]
                                 else -v if closes[i] < closes[i - 1] else 0.0)
        out.append(run)
    return out


def _fetch_one_cloud(token, code, count):
    base, suf = code.split(".")
    setcode = {"SH": 1, "SZ": 0, "BJ": 2}.get(suf)
    if setcode is None:
        return code, None, ""
    resp = _cloud_post(token, "TdxShare.PBFXT", {
        "Head": {"Target": 0, "CharSet": "UTF8"},
        "Code": base, "Setcode": setcode,
        "Period": 4, "Startxh": 0, "WantNum": int(count), "TQFlag": 11,
        "MPData": 0, "HasAttachInfo": 1, "HasLtgb": 0, "ForRefresh": 0, "HasIpoPrice": 0})
    bars = []
    for b in resp.get("ListItem") or []:
        it = b.get("Item") or []
        if len(it) >= 9:
            try:
                bars.append((str(it[0]), float(it[5]), float(it[8]), float(it[6])))
            except (TypeError, ValueError):
                continue
    bars.sort(key=lambda x: x[0])
    if len(bars) < 20:
        return code, None, ""
    closes = [b[1] for b in bars]
    vols = [b[2] for b in bars]
    amts = [b[3] / 1e4 for b in bars]          # 元 -> 万元（score_one 约定）
    obv = _obv_series(closes, vols)
    maobv = _sma_series(obv, 30)
    ma = {5: _sma(closes, 5), 10: _sma(closes, 10),
          20: _sma(closes, 20), 60: _sma(closes, 60),
          "ma20_hist": _sma_series(closes, 20)}
    name = ((resp.get("AttachInfo") or {}).get("Name")) or ""
    return code, (closes, ma, obv, maobv, vols, amts), name


def fetch_chunk_cloud(codes, count, workers=6):
    """云端通道：逐只 PBFXT 取K线，本地复算 OBV/MA。返回同构 {code: 六元组} + {code: name}。"""
    token = _cloud_token()
    out, names = {}, {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_fetch_one_cloud, token, c, count): c for c in codes}
        for f in as_completed(futs):
            try:
                code, data, name = f.result()
            except Exception as exc:  # noqa: BLE001
                print(f"[cloud warn] {futs[f]}: {exc!r}", file=sys.stderr)
                continue
            if data is not None:
                out[code] = data
            if name:
                names[code] = name
    return out, names


# ---------------------------------------------------------------- 取数

def fetch_chunk(tq, codes, count, div):
    """一块股票的 OBV / MA / 收盘 / 量 / 额序列。返回 {code: (close, ma, obv, maobv, vol, amt)}。"""
    kw = dict(stock_period="1d", start_time="", end_time="",
              count=count, dividend_type=div)
    obv_raw = tq.formula_process_mul_zb(
        formula_name="OBV", formula_arg="30", return_count=60,
        return_date=False, stock_list=codes, xsflag=2, **kw)
    ma_raw = tq.formula_process_mul_zb(
        formula_name="MA", formula_arg="5,10,20,60", return_count=6,
        return_date=False, stock_list=codes, xsflag=3, **kw)
    bars = tq.get_market_data(
        field_list=["close", "volume", "amount"], stock_list=codes, period="1d",
        start_time="", end_time="", count=60,
        dividend_type={0: "none", 1: "front", 2: "back"}[div], fill_data=True)
    closes = bars.get("Close") if isinstance(bars, dict) else None
    vols = bars.get("Volume") if isinstance(bars, dict) else None
    amts = bars.get("Amount") if isinstance(bars, dict) else None
    cols = list(closes.columns) if closes is not None else []

    def _series(frame, code):
        if frame is None or code not in cols:
            return []
        return [None if v != v else float(v) for v in frame[code].tolist()]

    out = {}
    for code in codes:
        ob = obv_raw.get(code) if isinstance(obv_raw, dict) else None
        mr = ma_raw.get(code) if isinstance(ma_raw, dict) else None
        if not isinstance(ob, dict) or not isinstance(mr, dict):
            continue
        ma = {5: _at(_vals(mr.get("MA1")), 0), 10: _at(_vals(mr.get("MA2")), 0),
              20: _at(_vals(mr.get("MA3")), 0), 60: _at(_vals(mr.get("MA4")), 0),
              "ma20_hist": _vals(mr.get("MA3"))}
        out[code] = (_series(closes, code), ma, _vals(ob.get("OBV")),
                     _vals(ob.get("MAOBV")), _series(vols, code), _series(amts, code))
    return out


def main():
    ap = argparse.ArgumentParser(description="OBV+MA 量价共振扫描")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--universe", help="系统分类码：5 全A / 23 沪深300 / 24 中证500 / 0 自选股")
    g.add_argument("--codes", help="逗号分隔的代码，如 600674.SH,000001.SZ")
    ap.add_argument("--count", type=int, default=250,
                    help="K线根数，务必固定以保证 OBV 可比（默认 250）")
    ap.add_argument("--dividend", type=int, default=1, choices=[0, 1, 2],
                    help="0 不复权 / 1 前复权 / 2 后复权")
    ap.add_argument("--chunk", type=int, default=60, help="每批股票数")
    ap.add_argument("--top", type=int, default=30, help="打印前 N 名")
    ap.add_argument("--min-score", type=float, default=0.0, help="只保留 >= 该分数")
    ap.add_argument("--quadrant", help="只保留该象限，如 双多共振")
    ap.add_argument("--no-topdiv", action="store_true", help="剔除顶背离标的")
    ap.add_argument("--include-st", action="store_true",
                    help="保留 ST/*ST 标的（默认剔除：5% 涨跌幅限制 + 退市风险，不适合本策略）")
    ap.add_argument("--sector", action="store_true",
                    help="标的为板块指数(881xxx)：OBV 与 Volume 同单位，退潮计算不做 ÷100（个股模式不受影响）")
    ap.add_argument("--min-amount", type=float, default=0.0,
                    help="20 日日均成交额下限（亿元）。薄票的 OBV 回撤天数噪音大，选股建议 >=1")
    ap.add_argument("--out", help="结果写 CSV 到此路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 打印（个股诊断用）")
    ap.add_argument("--channel", choices=["local", "cloud"], default="local",
                    help="数据通道：local=tqcenter 本地终端（默认，支持 --universe）；"
                         "cloud=tdxhub 云端（只需 token，不支持 --universe，用 --codes/--codes-file）")
    ap.add_argument("--codes-file", help="清单文件（每行一个代码，# 注释），cloud 模式批量入口")
    args = ap.parse_args()

    if args.channel == "cloud":
        if args.universe:
            ap.error("--channel cloud 不支持 --universe（云端无股票池接口）；用 --codes / --codes-file")
        if args.sector:
            print("[cloud] 提示：云端通道 OBV 与 Volume 同源自算，无需 --sector", file=sys.stderr)
        token = _cloud_token()
        names = {}
        if args.codes:
            codes = [c.strip() for c in args.codes.split(",") if c.strip()]
        elif args.codes_file:
            codes = [ln.strip() for ln in open(args.codes_file, encoding="utf-8-sig")
                     if ln.strip() and not ln.strip().startswith("#")]
        else:
            ap.error("cloud 模式需要 --codes 或 --codes-file")
        n0 = len(codes)
        rows = []
        done = 0
        for i in range(0, len(codes), max(args.chunk, 60)):
            chunk = codes[i:i + max(args.chunk, 60)]
            data, cn = fetch_chunk_cloud(chunk, args.count)
            names.update(cn)
            if not args.include_st:
                chunk = [c for c in chunk if "ST" not in names.get(c, "").upper()]
            for code in chunk:
                seq = data.get(code)
                if not seq:
                    continue
                # 云端 obv 与 vol 同源自算、单位一致 → 走 sector=True 的量纲路径（不 ÷100）
                r = score_one(code, *seq, sector=True)
                if r:
                    r["name"] = names.get(code, "")
                    rows.append(r)
            done += len(chunk)
            print(f"[scan/cloud] {min(done, len(codes))}/{len(codes)}", file=sys.stderr)
        _finish(rows, args)
        return

    tq = _connect()
    names = {}
    if args.codes:
        codes = [c.strip() for c in args.codes.split(",") if c.strip()]
        for c in codes:                      # --codes 模式逐个查名，量小无所谓
            i = tq.get_stock_info(c)
            if isinstance(i, dict):
                names[c] = i.get("Name", "")
    else:
        raw = tq.get_stock_list(args.universe, list_type=1) or []
        for it in raw:
            if isinstance(it, dict) and "." in str(it.get("Code", "")):
                names[it["Code"]] = it.get("Name", "")
            elif isinstance(it, str) and "." in it:
                names[it] = ""
        codes = list(names)
    n0 = len(codes)
    if not args.include_st:
        codes = [c for c in codes if "ST" not in names.get(c, "").upper()]
    print(f"[scan] 候选 {len(codes)} 只（剔除 ST {n0 - len(codes)} 只），"
          f"K线 {args.count} 根", file=sys.stderr)

    rows = []
    for i in range(0, len(codes), args.chunk):
        chunk = codes[i:i + args.chunk]
        try:
            data = fetch_chunk(tq, chunk, args.count, args.dividend)
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] 第 {i // args.chunk + 1} 批失败：{exc}", file=sys.stderr)
            continue
        for code, (close, ma, obv, maobv, vol, amt) in data.items():
            r = score_one(code, close, ma, obv, maobv, vol, amt, sector=args.sector)
            if r:
                r["name"] = names.get(code, "")
                rows.append(r)
        print(f"[scan] {min(i + args.chunk, len(codes))}/{len(codes)}", file=sys.stderr)

    _finish(rows, args)


def _finish(rows, args):
    rows = [r for r in rows if r["score"] >= args.min_score]
    if args.quadrant:
        rows = [r for r in rows if r["quadrant"] == args.quadrant]
    if args.no_topdiv:
        rows = [r for r in rows if not r["top_div"]]
    if args.min_amount:
        rows = [r for r in rows if r["amt20_yi"] >= args.min_amount]
    # 同分时：量能分高者优先，再看 OBV 位置，最后偏好乖离小的（不追高）
    rows.sort(key=lambda r: (-r["score"], -r["vol_score"],
                             -r["obv_pos_pct"], r["bias20_pct"]))

    if args.out and rows:
        with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"[scan] 已写出 {len(rows)} 行 -> {args.out}", file=sys.stderr)

    if args.json:
        print(json.dumps(rows[:args.top], ensure_ascii=False, indent=2))
        return
    def _pad(s, w):          # 中文占两列，手工对齐
        return s + " " * max(0, w - sum(2 if ord(ch) > 127 else 1 for ch in s))

    head = (f"{'代码':<12}{'名称':<10}{'总分':>6}{'价格':>6}{'量能':>6}  {'象限':<10}{'评级':<7}"
            f"{'收盘':>8}{'乖离%':>8}{'OBV位':>7}{'回撤天':>8}{'额(亿)':>8}  标记")
    print(head)
    for r in rows[:args.top]:
        flag = ("顶背离" if r["top_div"] else "") + ("底背离" if r["bot_div"] else "")
        if r["dd_penalty"]:
            flag += f" 量能退潮{r['dd_penalty']:.0f}"
        print(f"{r['code']:<12}{_pad(r.get('name', '')[:6], 9)}"
              f"{r['score']:>6}{r['price_score']:>6}{r['vol_score']:>6}  "
              f"{r['quadrant']:<10}{r['rating']:<7}{r['close']:>8}"
              f"{r['bias20_pct']:>8}{r['obv_pos_pct']:>7}{r['obv_dd_days']:>8}"
              f"{r['amt20_yi']:>8}  {flag}")
    print(f"\n共 {len(rows)} 只通过筛选（显示前 {min(args.top, len(rows))} 只）")


if __name__ == "__main__":
    main()
