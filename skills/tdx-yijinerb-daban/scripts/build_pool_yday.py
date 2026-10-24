# -*- coding: utf-8 -*-
"""临时脚本 v2：竞价窗口内重建"昨日首板"监测池（10/21），供 run_modeB --pool 使用。
v2 变更：B007 return_count=2 回溯不可靠（两档旗标疑似均指向今日竞价bar，与日K截面 44 家涨停对不上）。
改为日K截面锚定：一次全主板 12 日K 扫描 → close==涨停价 判昨日涨停 → 验证首板 → regime 同源计算。
ZDT 明细（首封时间/开板次数/封单）竞价窗口不可得 → fdje=None，如实标注。
"""
import json
import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import (fresh_first_board_check, lianban_from_closes, quality_score, tradable, regime_label,
                     index_bars, regime_features)
import common

YDAY = "20261021"
POOLF = f"modeA-pool-{YDAY}.json"


def board_type_from_ohlc(o, h, l, c, prev_close):
    """昨日 OHLC → 板型（词表与 scoring 一致）。"""
    if not c or not prev_close:
        return ""
    zt = round(prev_close * 1.1 + 1e-9, 2)
    if abs(c - zt) > 0.011:
        return ""
    tol = 0.011
    if o is not None and l is not None and abs(o - zt) < tol and abs(l - zt) < tol:
        return "一字板(涨停)"
    if o is not None and l is not None and abs(o - zt) < tol and l < zt - 0.005:
        return "Ｔ字板(涨停)"
    return "换手板(涨停)"


def main():
    common.init_tq()
    stocks = common.get_all_a_stocks()
    if not stocks:
        print("未取得沪深A股列表（终端未启动？）")
        sys.exit(1)

    # 1) 一次全主板 12 日K（regime 与首板验证同源）
    print(f"[K线] 全主板 {len(stocks)} 只 × 12 bar（约1分钟）...")
    klines = common.fetch_klines(list(stocks), count=12)
    bars = index_bars(klines)
    cal = sorted({d for m in bars.values() for d in m})
    if YDAY not in cal:
        print(f"日K截面无 {YDAY}，终止")
        sys.exit(1)
    rg = regime_features(bars, cal, YDAY) or {}
    print(f"[regime] 昨日({YDAY}) 涨停 {rg.get('ztCount')} 家 / 跌停 {rg.get('dtCount')} 家 / "
          f"炸板率 {rg.get('zhaRate')}% / 昨日涨停今日均涨 {rg.get('ytPrem')}%")

    # 2) 日K截面判昨日涨停 + 首板验证 + 板型重建
    pool, skipped = [], []
    n_zt_y = 0
    for full, kl in klines.items():
        ds = [str(d) for d in kl.get("dates") or []]
        if YDAY not in ds:
            continue
        yi = ds.index(YDAY)
        o = (kl.get("open") or [None] * (yi + 1))[yi]
        h = (kl.get("high") or [None] * (yi + 1))[yi]
        l = (kl.get("low") or [None] * (yi + 1))[yi]
        c_y = (kl.get("close") or [None] * (yi + 1))[yi]
        prev_c = (kl.get("close") or [None] * (yi + 1))[yi - 1] if yi >= 1 else None
        if not c_y or not prev_c:
            continue
        zt_y = round(prev_c * 1.1 + 1e-9, 2)
        if abs(c_y - zt_y) > 0.011:
            continue  # 昨日非涨停
        n_zt_y += 1
        closes_upto = (kl.get("close") or [])[:yi + 1]
        fb = fresh_first_board_check(closes_upto)
        if not fb["ok"] or not fb["isFirst"]:
            skipped.append((full, f"连板/非首板 chg={fb['today'] and round(fb['today'],1)}"))
            continue
        lianban = lianban_from_closes(closes_upto)
        bt = board_type_from_ohlc(o, h, l, c_y, prev_c)
        if not bt:
            skipped.append((full, "涨停价校验不符"))
            continue
        zt_amount = (kl.get("amount") or [None] * (yi + 1))[yi]
        s = {
            "code": common.pure_code(full), "name": stocks.get(full, ""),
            "setcode": "1" if full.endswith(".SH") else "0",
            "chg": fb["today"], "todayChg": fb["today"],
            "firstTime": None, "lastTime": None,
            "openCnt": None, "lianban": lianban,
            "boardType": bt, "theme": "", "reason": "",
            "fdje": None, "maxFdje": None, "ztAmount": zt_amount,
            "fengLiu": None, "floatCap": None, "fcb": None,
            "dataDate": YDAY,
            "ydayOpen": o, "ydayHigh": h, "ydayLow": l, "ydayClose": c_y,
        }
        pool.append(s)

    print(f"[截面] 昨日涨停 {n_zt_y} 家 → 首板验证通过 {len(pool)} 只；剔除 {len(skipped)} 只")
    for c, why in skipped[:20]:
        print(f"  - {c} {stocks.get(c,'')}: {why}")

    # 3) 候选逐只：竞价快照（流通市值等）+ 概念题材 + 质量分
    for s in pool:
        full = common.full_code(s["code"], s["setcode"])
        qs = common.build_quote_snapshot(full)
        if qs:
            s.update({k: qs.get(k) for k in
                      ["floatCap", "qNow", "close", "open", "high", "low", "volume", "amount", "lb", "hsl",
                       "average", "inside", "outside", "wtb", "nowVol", "ztPrice", "dtPrice", "zsz", "ltgb", "cazaf"]})
        # 不做 close_bid_seal 补位——今日竞价五档 ≠ 昨日收盘封单
        q = quality_score(s)
        q["notes"].append("封板明细缺失(竞价窗口ZDT已清零：首封时间/开板/封单不可得，质量分仅板型+基准)")
        s.update({"qualityScore": q["score"], "score": q["score"], "notes": q["notes"],
                  "tradable": tradable(s), "todayChg": s["chg"],
                  "themeSource": "concept-approx", "fdjeSource": None})
        s["theme"] = common.get_concept_theme(full)

    pool.sort(key=lambda p: (-p["score"], -(p.get("fengLiu") or 0)))

    meta = {"date": YDAY, "dataDate": YDAY, "generated": datetime.now().isoformat(),
            "regimeZtCount": n_zt_y, "poolCount": len(pool), "scriptVersion": "3.3.3-local-auction-rebuild-v2",
            "endpoint": "local-tqcenter", "themeSource": "concept-approx", "zdtAvailable": False,
            "fdjeFilled": 0, "regime": rg, "regimeLabel": regime_label(rg.get("dtCount"))}
    with open(POOLF, "w", encoding="utf-8") as f:
        json.dump({**meta, "pool": pool}, f, ensure_ascii=False, indent=2)
    os.makedirs(os.path.join("history", YDAY), exist_ok=True)
    with open(os.path.join("history", YDAY, "modeA-pool.json"), "w", encoding="utf-8") as f:
        json.dump({**meta, "pool": pool}, f, ensure_ascii=False, indent=2)

    print(f"[写出] {POOLF} + history/{YDAY}/modeA-pool.json")
    print("\n全部候选（质量分序）：")
    for p in pool:
        print(f"  {p['code']} {p['name']} {p['score']}分 {p['boardType']} 题材={p['theme'][:36]}")


if __name__ == "__main__":
    main()
