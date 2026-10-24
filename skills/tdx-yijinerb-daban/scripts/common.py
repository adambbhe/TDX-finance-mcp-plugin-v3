# -*- coding: utf-8 -*-
"""一进二打板 · 本地数据层（tqcenter 直连，不走 MCP / 不需要 token）。
前置：本机通达信终端(TQ)已启动。所有函数出错返回 None/{}，调用方自行判空。"""
import os
import re
import sys

# tqcenter 内部 print 含 emoji，GBK 控制台会崩 → 先包 UTF-8（只包一次，重复包装会因
# 第一层 Wrapper 被 GC 关闭底层 buffer 而炸 "I/O operation on closed file"）
def _wrap_utf8(stream):
    import io
    if not hasattr(stream, "buffer"):
        return stream
    if isinstance(stream, io.TextIOWrapper) and (stream.encoding or "").lower().replace("-", "") == "utf8":
        return stream
    return io.TextIOWrapper(stream.buffer, encoding="utf-8", errors="replace")


if hasattr(sys.stdout, "buffer"):
    sys.stdout = _wrap_utf8(sys.stdout)
if hasattr(sys.stderr, "buffer"):
    sys.stderr = _wrap_utf8(sys.stderr)

TQ_PATH = r"D:\new_tdx_mock\PYPlugins\sys"

_tq = None


def init_tq(force=False):
    """懒初始化（离线测试 import 本模块不会连终端）。force=True 强制重连。"""
    global _tq
    if _tq is None or force:
        if _tq is not None:
            try:
                _tq.close()
            except Exception:
                pass
            _tq = None
        if TQ_PATH not in sys.path:
            sys.path.insert(0, TQ_PATH)
        from tqcenter import tq  # noqa
        tq.initialize(__file__)
        _tq = tq
    return _tq


def norm_date(v):
    s = str(v)
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", s)
    if m:
        return m.group(1) + m.group(2) + m.group(3)
    return s


def fnum(v):
    from scoring import num
    return num(v)


# ---------- 股票列表 ----------

def get_all_a_stocks():
    """全A主板 {full_code: name}（600xxx.SH / 000xxx.SZ，剔 ST）。
    ⚠️ tqcenter 所有数据接口都要求带市场后缀的完整代码。"""
    tq = init_tq()
    res = tq.get_stock_list(market="50", list_type=1)  # 50=沪深A股
    if not isinstance(res, list):
        res = (res or {}).get("data") if isinstance(res, dict) else None
    stocks = {}
    for it in res or []:
        code = str(it.get("Code") or it.get("code") or "")
        name = str(it.get("Name") or it.get("name") or "")
        if not code:
            continue
        pure = code.split(".")[0]
        if not (pure.startswith("60") or pure.startswith("00")):
            continue  # 仅主板
        if re.search(r"ST", name, re.I):
            continue
        stocks[code] = name
    return stocks


def pure_code(code):
    return str(code).split(".")[0]


def full_code(code, setcode):
    """纯代码 + setcode → 带后缀完整代码。"""
    code = str(code)
    if "." in code:
        return code
    return f"{code}.SH" if str(setcode) == "1" else f"{code}.SZ"


def _chunks(seq, n=60):
    """tqcenter 引擎实用批量规模 ~60 只/批（600 只会静默返回空）。"""
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


# ---------- 涨停池（B007 沪深京涨跌停选股） ----------

def _xg_selected(v):
    """宽容解析选股返回值（形状随引擎版本可能是数值/列表/dict）。"""
    if v is None:
        return False
    if isinstance(v, dict):
        return any(_xg_selected(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return any(_xg_selected(x) for x in v)
    try:
        return float(v) > 0.5
    except (TypeError, ValueError):
        return False


def select_zt_codes(stocks):
    """B007 跑全A（分批）→ 当日涨停代码列表。"""
    tq = init_tq()
    codes = list(stocks.keys())
    out = []
    for chunk in _chunks(codes):
        res = tq.formula_process_mul_xg(formula_name="B007", stock_list=chunk,
                                        return_count=1, stock_period="1d", count=10, dividend_type=0)
        if isinstance(res, dict):
            out.extend(c for c, v in res.items() if c != "ErrorId" and _xg_selected(v))
    return out


# ---------- 涨跌停明细（首封时间/开板次数/最大封单） ----------

def fetch_zdt_details(codes):
    """批量涨跌停数据（分批）→ {full_code: {FirstTimeZT, LastTimeZT, OpenTimesZT, FDVolMaxZT, ...}}"""
    tq = init_tq()
    import json
    out = {}
    for chunk in _chunks(codes):
        res = tq.get_zdt_data(stock_list=chunk)
        if not isinstance(res, dict):
            print("[ZDT] 涨跌停明细返回异常（本批跳过）")
            continue
        for code, d in res.items():
            if isinstance(d, dict):
                out[code] = d
            elif isinstance(d, str):
                try:
                    out[code] = json.loads(d)
                except Exception:
                    pass
    return out


# ---------- 日K线 ----------

def fetch_klines(codes, count=6, dividend_type="none"):
    """批量日K（不复权，内部分批）→ {code: {"dates":[YYYYMMDD], "open":[], "high":[], "low":[], "close":[], "volume":[手], "amount":[元]}}
    各列表按日期升序（旧→新）。"""
    tq = init_tq()
    if not codes:
        return {}
    out = {}
    for chunk in _chunks(codes):
        out.update(_fetch_klines_chunk(chunk, count, dividend_type))
    return out


def _fetch_klines_chunk(codes, count, dividend_type):
    tq = init_tq()
    res = tq.get_market_data(field_list=["Open", "High", "Low", "Close", "Volume", "Amount"],
                             stock_list=codes, period="1d", count=count,
                             dividend_type=dividend_type, fill_data=False)
    if not isinstance(res, dict):
        print(f"[K线] {len(codes)} 只返回异常")
        return {}
    frames = {}
    for f in ["Open", "High", "Low", "Close", "Volume", "Amount"]:
        df = res.get(f)
        if df is None:
            df = res.get(f.capitalize())
        if df is not None:
            frames[f] = df
    if not frames:
        return {}
    sample = next(iter(frames.values()))
    try:
        idx = [norm_date(x) for x in list(sample.index)]
        cols = [str(c) for c in sample.columns]
    except Exception:
        return {}
    out = {c: {k.lower(): [] for k in frames} | {"dates": []} for c in cols}
    for i, d in enumerate(idx):
        for c in cols:
            if c not in out:
                continue
            out[c]["dates"].append(d)
            for f, df in frames.items():
                try:
                    v = df.iloc[i][c]
                    import math
                    v = None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v)
                    if f == "Amount" and v is not None:
                        v *= 1e4   # 日K Amount 原始单位为万元 → 元（与 docstring 一致）
                    out[c][f.lower()].append(v)
                except Exception:
                    out[c][f.lower()].append(None)
    return out


# ---------- 个股快照（竞价/盘后通用；9:25-9:29 窗口内 Now=竞价撮合价、Volume=竞价量） ----------

def _zt_dt_price(last_close):
    if not last_close:
        return None, None
    zt = round(last_close * 1.1 + 1e-9, 2)   # 主板 10%，加容差防浮点
    dt = round(last_close * 0.9 - 1e-9, 2)
    return zt, dt


def fetch_raw_snapshot(code, retries=2):
    """快照，失败自动重连重试（行情会话偶发波动，表现为 server return none）。"""
    tq = init_tq()
    for i in range(retries + 1):
        res = tq.get_market_snapshot(stock_code=code)
        if isinstance(res, dict) and res.get("Now") is not None:
            return res
        if i < retries:
            init_tq(force=True)
    return {}


def fetch_stock_base(code):
    tq = init_tq()
    res = tq.get_stock_info(stock_code=code)
    return res if isinstance(res, dict) else {}


def build_quote_snapshot(code):
    """组装与原云端 PBHQInfo 等价的快照字段（缺失项自算/置 None）。
    注意：本地快照无 LB 量比字段 → lb=None（评分自动跳过并标注）。"""
    snap = fetch_raw_snapshot(code)
    if not snap:
        return {}
    base = fetch_stock_base(code)
    g = fnum
    now = g(snap.get("Now")) or g(snap.get("LastClose"))
    close = g(snap.get("LastClose"))
    zt, dt = _zt_dt_price(close)
    buyv = [g(x) or 0 for x in (snap.get("Buyv") or [])[:5]]
    sellv = [g(x) or 0 for x in (snap.get("Sellv") or [])[:5]]
    tb, ts = sum(buyv), sum(sellv)
    wtb = (tb - ts) / (tb + ts) * 100 if (tb + ts) else None
    act = g(base.get("ActiveCapital"))          # 流通股本(万股)
    zgb = g(base.get("J_zgb"))                  # 总股本(万股)
    float_cap = act * 1e4 * now if (act and now) else None
    zsz = zgb * 1e4 * now if (zgb and now) else None
    vol_hand = g(snap.get("Volume"))            # 手
    amount_wan = g(snap.get("Amount"))          # 万元
    return {
        "floatCap": float_cap, "qNow": now, "close": close,
        "open": g(snap.get("Open")), "high": g(snap.get("Max")), "low": g(snap.get("Min")),
        "volume": vol_hand, "amount": amount_wan * 1e4 if amount_wan is not None else None,  # →元
        "lb": None,                      # 本地快照无量比字段，如实置空
        "hsl": (vol_hand * 100 / (act * 1e4) * 100) if (vol_hand is not None and act) else None,
        "average": g(snap.get("Average")),
        "inside": g(snap.get("Inside")), "outside": g(snap.get("Outside")),
        "wtb": wtb, "nowVol": g(snap.get("NowVol")),
        "bid1p": g((snap.get("Buyp") or [None])[0]), "bid1v": buyv[0] if buyv else None,
        "ask1v": sellv[0] if sellv else None,      # 封单补位用（ZDT 缺失时）
        "ztPrice": zt, "dtPrice": dt, "zsz": zsz, "ltgb": act,
        "cazaf": ((now / close - 1) * 100) if (now and close) else None,
    }


def fetch_bid_quote(code):
    """竞价口径（modeB 用）：9:25-9:29 窗口 Now=撮合价、Volume=竞价量。"""
    snap = fetch_raw_snapshot(code)
    if not snap:
        return {"ok": False, "err": "snapshot empty"}
    g = fnum
    now, close = g(snap.get("Now")), g(snap.get("LastClose"))
    op = g(snap.get("Open"))
    zt, _ = _zt_dt_price(close)
    buyv = [g(x) or 0 for x in (snap.get("Buyv") or [])[:5]]
    sellv = [g(x) or 0 for x in (snap.get("Sellv") or [])[:5]]
    tb, ts = sum(buyv), sum(sellv)
    return {
        "now": now, "close": close, "open": op,
        "vol": g(snap.get("Volume")), "lb": None,   # 量比不可得，评分自动降级
        "wtb": (tb - ts) / (tb + ts) * 100 if (tb + ts) else None,
        "hqDate": None,
        "ztPrice": zt,
        "kaiPct": (now / close - 1) * 100 if (now and close) else None,
        # 开盘价 = 9:25 集合竞价成交价，9:25 之后任何时刻都稳定（Now 只在 9:25-9:29 等于竞价价）
        "openPct": (op / close - 1) * 100 if (op and close) else None,
        "ok": True, "err": None,
    }


# ---------- 概念板块（替代云端"涨停原因/题材"，近似源） ----------

def get_concept_theme(code):
    """所属概念板块名拼接（取概念类前 5 个），如 "人形机器人.高端装备.机器人概念"。"""
    tq = init_tq()
    res = tq.get_relation(stock_code=code)
    items = res if isinstance(res, list) else (res or {}).get("data") if isinstance(res, dict) else None
    names = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        if str(it.get("BlockType") or "") == "概念":
            nm = str(it.get("BlockName") or "").strip()
            if nm and nm not in names:
                names.append(nm)
        if len(names) >= 5:
            break
    return ".".join(names) if names else ""


# ---------- 市场环境（全主板日K截面；模式A 盘后算一次写进 pool meta） ----------

def market_regime(stocks, date_key):
    """全主板 12 日K → scoring.regime_features（跌停家数/炸板率/昨日晋级率等）。约 50 批，~1 分钟。"""
    from scoring import index_bars, regime_features
    bars = index_bars(fetch_klines(list(stocks), count=12))
    cal = sorted({d for m in bars.values() for d in m})
    if date_key not in cal:
        date_key = cal[-1] if cal else date_key
    return regime_features(bars, cal, date_key)


# ---------- 指数（modeB 市场闸门） ----------

def fetch_index_quote(idx_code):
    """指数快照 → {now, close, kaiPct}。idx_code: '000001.SH' 上证 / '399001.SZ' 深成 / '399006.SZ' 创业板"""
    snap = fetch_raw_snapshot(idx_code)
    if not snap:
        return {"now": None, "close": None, "kaiPct": None}
    g = fnum
    now, close = g(snap.get("Now")), g(snap.get("LastClose"))
    return {"now": now, "close": close,
            "kaiPct": (now / close - 1) * 100 if (now and close) else None}


def trading_date_key():
    """最近交易日 YYYYMMDD（盘后=当日）。"""
    tq = init_tq()
    res = tq.get_trading_dates(market="SH", start_time="", end_time="", count=1)
    if isinstance(res, (list, tuple)) and res:
        return str(res[-1])[:8]
    res = tq.get_trading_dates(market="SH", start_time="20260101", end_time="20261231", count=250)
    if isinstance(res, (list, tuple)) and res:
        return str(res[-1])[:8]
    return None
