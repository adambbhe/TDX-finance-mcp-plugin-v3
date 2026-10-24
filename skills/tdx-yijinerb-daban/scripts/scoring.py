# -*- coding: utf-8 -*-
"""一进二打板 · 纯逻辑评分函数（自原 mjs 版本逐行移植，阈值 v3.2.4 / 442 样本校准）。
不触网、不 import tqcenter，可离线单测。"""

FEATURE_COLS = [
    "dataDate", "code", "name", "setcode", "chg", "todayChg", "firstTime", "lastTime", "openCnt", "lianban",
    "boardType", "theme", "reason", "fdje", "maxFdje", "ztAmount", "fengLiu", "floatCap", "fcb", "qualityScore", "tradable",
    "qNow", "close", "open", "high", "low", "volume", "amount", "lb", "hsl", "average", "inside", "outside", "wtb", "nowVol",
    "ztPrice", "dtPrice", "zsz", "ltgb", "cazaf",
]
BID_COLS = ["bidDay", "poolDate", "regime", "ztCount", "code", "name", "setcode", "kaiPct", "lb", "wtb", "ztPrice",
            "now", "close", "qualityScore", "auction", "base", "posBonus", "final", "hotTheme", "position", "tradable", "selected"]
OUTCOME_COLS = ["t1_open", "t1_high", "t1_low", "t1_close", "t1_chg", "t1_sealed", "entry",
                "t2_open", "t2_high", "t2_low", "t2_close", "t2_gap", "t2_close_ret", "t2_pending",
                "t3_close", "t3_ret_fromT2", "sealed", "touched", "nextHigh"]


def num(v):
    if v is None:
        return None
    try:
        n = float(str(v).replace(",", "").replace(" ", ""))
    except (TypeError, ValueError):
        return None
    return n


def csv_esc(v):
    if v is None:
        return ""
    t = str(v)
    if any(c in t for c in '",\n'):
        return '"' + t.replace('"', '""') + '"'
    return t


def fmt_yi(v):
    n = num(v)
    if n is None:
        return "N/A"
    if n >= 1e8:
        return f"{n / 1e8:.2f}亿"
    if n >= 1e4:
        return f"{n / 1e4:.0f}万"
    return str(n)


def pct_str(v):
    return "N/A" if num(v) is None else f"{v * 100:.2f}%"


def setcode_of(code):
    code = str(code or "")
    if code.startswith("60"):
        return "1"
    if code.startswith("00"):
        return "0"
    return None  # 仅主板


# ---- 首板验证 / 连板天数（纯计算，输入收盘价序列 旧→新）----
def fresh_first_board_check(closes):
    """原 mjs isFreshFirstBoard 的纯计算部分：当日>=9.8% 且 前两日均<9.8%。"""
    cl = [c for c in closes if c is not None]
    n = len(cl)
    if n < 4:
        return {"ok": False, "today": None, "isFirst": False}
    chg = lambda a, b: (cl[a] / cl[b] - 1) * 100
    today = chg(n - 1, n - 2)
    return {"ok": True, "today": today, "isFirst": today >= 9.8 and chg(n - 2, n - 3) < 9.8 and chg(n - 3, n - 4) < 9.8}


def lianban_from_closes(closes):
    """连续涨停天数（含当日，从最新往前数 chg>=9.8%）。"""
    cl = [c for c in closes if c is not None]
    cnt = 0
    for i in range(len(cl) - 1, 0, -1):
        if (cl[i] / cl[i - 1] - 1) * 100 >= 9.8:
            cnt += 1
        else:
            break
    return cnt


# ---- 市场环境（全主板日K截面统计，纯计算）----
def index_bars(kl):
    """fetch_klines 结果 → {code: {date: (open, high, low, close)}}，丢弃缺收盘的 bar。"""
    out = {}
    for code, k in (kl or {}).items():
        ds = k.get("dates") or []
        m = {}
        for i, d in enumerate(ds):
            c = k["close"][i]
            if c:
                m[d] = (k["open"][i], k["high"][i], k["low"][i], c)
        out[code] = m
    return out


def _zt(prev_close):
    return round(prev_close * 1.1 + 1e-9, 2)


def _dt(prev_close):
    return round(prev_close * 0.9 - 1e-9, 2)


def regime_features(bars, cal, T, lookback=10):
    """T 日收盘后可得的情绪特征（主板 10% 口径）。cal=升序交易日列表；停牌（缺前一交易日 bar）的股票跳过。
    返回 None 表示数据不足。"""
    if T not in cal:
        return None
    i = cal.index(T)
    if i < 3:
        return None
    p1, p2, p3 = cal[i - 1], cal[i - 2], cal[i - 3]
    n = zt = touched = dt = up = first = 0
    yt_chg, first_prev_sealed, height = [], [], 0
    for m in bars.values():
        b, b1 = m.get(T), m.get(p1)
        if not b or not b1:
            continue
        n += 1
        o, h, l, c = b
        c1 = b1[3]
        z = _zt(c1)
        sealed = c >= z - 0.005
        zt += sealed
        touched += h >= z - 0.005
        dt += c <= _dt(c1) + 0.005
        up += c > c1
        b2 = m.get(p2)
        if b2:
            sealed1 = c1 >= _zt(b2[3]) - 0.005
            if sealed1:                                   # 昨日涨停 → 今日表现
                yt_chg.append((c / c1 - 1) * 100)
                b3 = m.get(p3)
                if b3 and not (b2[3] >= _zt(b3[3]) - 0.005):
                    first_prev_sealed.append(sealed)      # 昨日首板 → 今日是否晋级
            if sealed and not sealed1:
                b3 = m.get(p3)
                if b3 and (b2[3] / b3[3] - 1) * 100 < 9.8:
                    first += 1                            # 今日首板（=次日一进二母池）
        if sealed:                                        # 连板高度
            hgt, j = 1, i
            while hgt < lookback and j - 2 >= 0:
                cur, prv = m.get(cal[j - 1]), m.get(cal[j - 2])
                if not cur or not prv or cur[3] < _zt(prv[3]) - 0.005:
                    break
                hgt += 1; j -= 1
            height = max(height, hgt)
    if n < 500:
        return None
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    return {
        "date": T, "n": n, "ztCount": zt, "dtCount": dt, "firstCount": first,
        "zhaRate": (touched - zt) / touched * 100 if touched else None,   # 炸板率%
        "upRatio": up / n * 100,                                         # 上涨家数占比%
        "ytPrem": mean(yt_chg),                                          # 昨日涨停股今日平均涨幅%
        "ytBig": (sum(x <= -5 for x in yt_chg) / len(yt_chg) * 100) if yt_chg else None,  # 昨日涨停今日大面率%
        "promoRate": (sum(first_prev_sealed) / len(first_prev_sealed) * 100) if first_prev_sealed else None,  # 昨日首板今日晋级率%
        "height": height,                                                # 最高连板
    }


# ---- 市场环境闸门（v3.3.3；257 交易日全主板首板池回测，前2/3训练、后1/3验证）----
# 盘后：跌停家数（T 日）——唯一在训练/验证两段都稳定的盘后指标（涨停家数/炸板率/昨日晋级率/连板高度均无效，
#       原「涨停<40 停做」在两段都不成立：停做日晋级率反而更高）。
# 竞价：监测池平均高开（T+1 9:25）——晋级率/大面率最强的单一信号（Spearman +0.5 / −0.4）。
GATE_DT = 8          # 盘后跌停 ≥8 家 → 停做
GATE_POOL_GAP = 1.3  # 竞价池均高开 ≤1.3% → 停做


def regime_gate(dt_count=None, pool_gap=None):
    """返回 {"stop": bool, "reasons": [...], "checked": [...]}。缺失的指标跳过不判（并记入 checked 缺省）。"""
    reasons, checked = [], []
    if dt_count is not None:
        checked.append("dt")
        if dt_count >= GATE_DT:
            reasons.append(f"盘后跌停 {dt_count} 家 ≥{GATE_DT}")
    if pool_gap is not None:
        checked.append("gap")
        if pool_gap <= GATE_POOL_GAP:
            reasons.append(f"监测池竞价均高开 {pool_gap:.2f}% ≤{GATE_POOL_GAP}%")
    return {"stop": bool(reasons), "reasons": reasons, "checked": checked}


def regime_label(dt_count):
    """盘后预判（模式A 用）：仅基于跌停家数；最终以次日竞价闸门为准。"""
    if dt_count is None:
        return "未知"
    return "风险日(跌停≥%d，次日默认停做)" % GATE_DT if dt_count >= GATE_DT else "可观察(待次日竞价确认)"


# ---- 板型反推（JNLPSE/本地源对零开板股可能缺板型，用 open vs ztPrice 反推）----
def deduce_board_type(s, qs):
    bt = str((s or {}).get("boardType") or "").strip()
    if bt:
        return s["boardType"]
    qs = qs or {}
    op, zt = qs.get("open"), qs.get("ztPrice")
    if op is None or zt is None or zt == 0:
        return ""
    at_limit = abs(op - zt) < zt * 0.005
    oc = s.get("openCnt") or 0
    if oc == 0:
        return "一字板(涨停)" if at_limit else "换手板(零开板)"
    return "Ｔ字板(涨停)" if at_limit else "换手板(涨停)"


def close_bid_seal(bid1p, bid1v, ask1v, zt_price):
    """ZDT 封单缺失时的补位：收盘买一挂在涨停价且卖一为空 → 买一量(手)×100×涨停价（元）。
    返回 (金额, 是否封住)；价位/量缺失 → (None, None)，未封住 → (0.0, False)。"""
    if not zt_price or bid1p is None or bid1v is None:
        return None, None
    if abs(bid1p - zt_price) < 0.011 and not ask1v:
        return bid1v * 100 * zt_price, True
    return 0.0, False


# ---- 封板质量评分（封流比主指标 + 封成比 + 首封时间 + 板型 + 开板次数）----
def quality_score(s):
    sc = 40
    notes = []
    ft = str(s.get("firstTime") or "")
    if re_match(ft, r"^09:2[0-9]") or re_match(ft, r"^09:3"):
        sc += 20; notes.append("早盘封板")
    elif re_match(ft, r"^09:[45]") or re_match(ft, r"^10:[0-2]"):
        sc += 11; notes.append("上午封板")
    elif re_match(ft, r"^1[01]:"):
        sc += 5; notes.append("午前封板")
    elif re_match(ft, r"^1[3-5]:"):
        sc -= 5; notes.append("下午/尾盘封板(弱)")
    fl = s.get("fengLiu")
    if fl is not None:
        if fl >= 0.015:
            sc += 18; notes.append("封流比≥1.5%(极硬)")
        elif fl >= 0.008:
            sc += 12; notes.append("封流比0.8-1.5%(硬)")
        elif fl >= 0.004:
            sc += 6; notes.append("封流比0.4-0.8%(中)")
        else:
            notes.append("封流比<0.4%(偏软·近淘汰)")
    else:
        yi = (s.get("fdje") or 0) / 1e8
        if yi >= 5:
            sc += 12
        elif yi >= 2:
            sc += 8
        elif yi >= 0.5:
            sc += 4
    # v3.3.2：封成比改四档（219 样本晋级率 <8:14% / 8-16:18% / 16-32:27% / ≥32:43%，单调，p=0.003）
    fcb = s.get("fcb")
    if fcb is not None:
        if fcb >= 32:
            sc += 10; notes.append("封成比≥32(强)")
        elif fcb >= 16:
            sc += 6; notes.append("封成比16-32(中强)")
        elif fcb >= 8:
            sc += 2; notes.append("封成比8-16(达标)")
        else:
            notes.append("封成比<8(偏淘汰)")
    bt = str(s.get("boardType") or "")
    if "一字" in bt:
        sc += 4; notes.append("一字板")
    elif "Ｔ字" in bt or "T字" in bt:
        sc += 6; notes.append("T字板(分歧带强)")
    elif "换手" in bt:
        sc += 8; notes.append("换手板(利接力)")
    # v3.3.2：开板 1-2 次不再扣分（219 样本 0/1/2 次晋级率 25%/26%/24%，无区分度）；
    # ≥3 次保守轻扣 4 防烂板（该档 n=13，证据不足，仅作护栏）
    oc = s.get("openCnt")
    if oc is not None and oc >= 3:
        sc -= 4; notes.append(f"开板{oc}次(烂板护栏-4)")
    elif oc is not None and oc > 0:
        notes.append(f"开板{oc}次(不扣分)")
    elif oc == 0:
        notes.append("零开板(不加分·字段待核实)")
    if s.get("theme"):
        sc += 4
    return {"score": round(max(0, min(100, sc))), "notes": notes}


def re_match(s, pattern):
    import re
    return re.match(pattern, s) is not None


def tradable(s):
    bt = str(s.get("boardType") or "")
    if "一字" in bt:
        return "一字·次日多半买不进(仅监测)"
    if "Ｔ字" in bt or "T字" in bt:
        return "Ｔ字板·或有机会"
    return "留打板空间·可参与"


# ---- 模式B：竞价表现评分（高开45 + 量比30 + 委比25；本地通道量比可能缺失→该项自动跳过）----
def auction_score(q):
    notes = []
    sc = 0
    kp = q.get("kaiPct")
    if kp is None:
        return {"score": 0, "notes": ["无竞价数据"]}
    if 4.5 <= kp <= 7:
        sc += 45; notes.append(f"高开{kp:.1f}%(黄金)")
    elif 4 <= kp < 7.5:
        sc += 32; notes.append(f"高开{kp:.1f}%")
    elif 2 <= kp < 4.5:
        sc += 18; notes.append(f"高开偏低{kp:.1f}%")
    elif kp > 7.5:
        sc += 10; notes.append(f"高开透支{kp:.1f}%")
    else:
        notes.append(f"高开不足/低开{kp:.1f}%")
    lb = q.get("lb")
    if lb is not None:
        if lb >= 3:
            sc += 30; notes.append(f"量比{lb:.1f}强")
        elif lb >= 1.5:
            sc += 20; notes.append(f"量比{lb:.1f}")
        elif lb >= 1:
            sc += 10
        else:
            notes.append(f"量比{lb:.1f}弱")
    wtb = q.get("wtb")
    if wtb is not None:
        if wtb >= 50:
            sc += 25; notes.append(f"委比+{wtb:.0f}强")
        elif wtb >= 0:
            sc += 15; notes.append(f"委比+{wtb:.0f}")
        elif wtb >= -50:
            sc += 5
        else:
            notes.append(f"委比{wtb:.0f}弱")
    return {"score": min(100, sc), "notes": notes}


def tradable_b(q):
    if q.get("now") is None or q.get("close") is None:
        return "无数据"
    if q.get("ztPrice") is not None and q["now"] >= q["ztPrice"]:
        return "竞价顶一字·买不进(仅监测)"
    kp = q.get("kaiPct")
    if kp is not None and 4.5 <= kp <= 7:
        return "可参与(黄金高开)"
    if kp is not None and 4 <= kp < 7.5:
        return "可参与"
    if kp is not None and kp < 2:
        return "高开不足·弃"
    if kp is not None and kp > 7.5:
        return "高开透支·谨慎"
    return "观察"


# ---- 板块梯队/身位：按题材词聚类，组内按 base 分排龙头/卡位/跟风 ----
def theme_keys(t):
    import re
    parts = re.split(r"[.\s,，、]+", str(t or ""))
    out = []
    for x in parts:
        x = re.sub(r"(概念|板块|股)$", "", x)
        if 2 <= len(x) <= 8:
            out.append(x)
    return out


def cluster_position(items):
    """items: [{theme, base}]，原地写 hotTheme/themeCount/position/posBonus。
    v3.2.4: 卡位 0/25 封板 → -10 强降权。"""
    freq = {}
    for it in items:
        for k in theme_keys(it.get("theme")):
            freq[k] = freq.get(k, 0) + 1
    for it in items:
        ks = theme_keys(it.get("theme"))
        best, bf = (ks[0] if ks else "其它"), 0
        for k in ks:
            if freq.get(k, 0) > bf:
                bf = freq[k]
                best = k
        it["hotTheme"] = best if bf >= 2 else (ks[0] if ks else "其它")
        it["themeCount"] = bf
    groups = {}
    for it in items:
        groups.setdefault(it["hotTheme"], []).append(it)
    for g in groups.values():
        g.sort(key=lambda x: x.get("base") or 0, reverse=True)
        for i, it in enumerate(g):
            it["position"] = "独票" if len(g) < 2 else ("龙头" if i == 0 else ("卡位" if i == 1 else "跟风"))
            it["posBonus"] = 0 if len(g) < 2 else (15 if i == 0 else (-10 if i == 1 else 2))
    return items


# ---- 回测：特征分档（与 scoring-rules 一致；改阈值改这里再回测对比）----
class B:
    @staticmethod
    def fengLiu(v):
        if v is None:
            return "N/A"
        return "≥1.5%" if v >= 0.015 else "0.8-1.5%" if v >= 0.008 else "0.4-0.8%" if v >= 0.004 else "<0.4%"

    @staticmethod
    def fcb(v):
        if v is None:
            return "N/A"
        return "≥32" if v >= 32 else "16-32" if v >= 16 else "8-16" if v >= 8 else "<8"

    @staticmethod
    def firstTime(ft):
        s = str(ft or "")
        if re_match(s, r"^09:[0-3]"):
            return "早盘(<09:40)"
        if re_match(s, r"^09:[45]|^10:[0-2]"):
            return "上午(09:40-10:29)"
        if re_match(s, r"^1[0-1]:"):
            return "午前"
        return "午后"

    @staticmethod
    def openCnt(n):
        if n is None:
            return "N/A"
        return "0次" if n == 0 else "1次" if n == 1 else "≥2次"

    @staticmethod
    def board(bt):
        s = str(bt or "")
        return "一字板" if "一字" in s else "换手板" if "换手" in s else "盘中板"

    @staticmethod
    def quality(s):
        if s is None:
            return "N/A"
        return "≥85" if s >= 85 else "70-84" if s >= 70 else "60-69" if s >= 60 else "<60"


def aggregate(records, key, bucket_fn):
    g = {}
    for r in records:
        b = bucket_fn(r.get(key))
        g.setdefault(b, []).append(r)
    out = []
    for bucket, rs in g.items():
        n = len(rs)
        sealed = sum(1 for r in rs if r.get("sealed"))
        touched = sum(1 for r in rs if r.get("touched"))
        avg = sum(r.get("chg") or 0 for r in rs) / n
        out.append({"bucket": bucket, "n": n, "sealRate": sealed / n, "touchRate": touched / n, "avgChg": avg})
    out.sort(key=lambda x: -x["sealRate"])
    return out


def _pct(a, b):
    if a is None or b is None or not b:
        return None
    return (a / b - 1) * 100


def derive_window(T, t1, t2, t3):
    """给定 首板日T 与 T+1/T+2/T+3 的 OHLC，算三日窗口派生指标（纯函数）。"""
    if not T or not T.get("close") or not t1 or not t1.get("close"):
        return None
    t1chg = _pct(t1["close"], T["close"])
    t1hi = _pct(t1["high"], T["close"])
    entry = t1["close"]  # 打板成本近似：T+1 收盘
    return {
        "chg": t1chg, "sealed": t1chg >= 9.8, "touched": t1hi >= 9.8, "nextHigh": t1hi,
        "t1_open": t1["open"], "t1_high": t1["high"], "t1_low": t1["low"], "t1_close": t1["close"],
        "t1_chg": t1chg, "t1_sealed": t1chg >= 9.8, "entry": entry,
        "t2_open": t2["open"] if t2 else None, "t2_high": t2["high"] if t2 else None,
        "t2_low": t2["low"] if t2 else None, "t2_close": t2["close"] if t2 else None,
        "t2_gap": _pct(t2["open"], entry) if t2 else None,
        "t2_close_ret": _pct(t2["close"], entry) if t2 else None,
        "t2_pending": not t2,
        "t3_close": t3["close"] if t3 else None,
        "t3_ret_fromT2": _pct(t3["close"], t2["close"]) if (t2 and t3) else None,
    }


def norm_zt_time(v):
    """涨跌停接口时间 → "HH:MM:SS"；无效值(0/空) → None。"""
    s = str(v or "").strip()
    if not s or s == "0":
        return None
    if ":" in s:
        return s
    digits = s.zfill(6)[-6:]
    if digits.isdigit():
        return f"{digits[:2]}:{digits[2:4]}:{digits[4:]}"
    import re
    return s if re.match(r"^\d{1,2}:\d{2}", s) else None


def to_feature_csv(pool):
    head = ",".join(FEATURE_COLS)
    body = "\n".join(",".join(csv_esc(p.get(c)) for c in FEATURE_COLS) for p in pool)
    return "﻿" + head + "\n" + body + "\n"  # ﻿ BOM 头
