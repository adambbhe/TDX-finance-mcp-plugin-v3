# -*- coding: utf-8 -*-
r"""市场环境闸门研究：全主板日K重建近一年首板池，T 日情绪特征 → T+1 一进二结果。
运行：py -3.13 _regime_study.py [--refetch]   （日K缓存 %TEMP%\yjeb_allk.pkl）
产出：%TEMP%\yjeb_regime_days.pkl（每日一行：T 日特征 + T+1 竞价特征 + 结果）"""
import os
import pickle
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
from scoring import _zt, index_bars, regime_features

CACHE = os.path.expandvars(r"%TEMP%\yjeb_allk.pkl")
OUT = os.path.expandvars(r"%TEMP%\yjeb_regime_days.pkl")

if os.path.exists(CACHE) and "--refetch" not in sys.argv:
    kl = pickle.load(open(CACHE, "rb"))
else:
    stocks = common.get_all_a_stocks()
    print("主板非ST:", len(stocks))
    kl = common.fetch_klines(list(stocks), count=260)
    common.init_tq().close()
    pickle.dump(kl, open(CACHE, "wb"))
bars = index_bars(kl)
cal = sorted({d for m in bars.values() for d in m})
print("日K只数:", len(bars), " 交易日:", cal[0], "~", cal[-1], len(cal))


def outcome(T):
    """T 日首板池 → T+1 结果；T+1 开盘（=竞价）特征。"""
    i = cal.index(T)
    p1, p2, t1 = cal[i - 1], cal[i - 2], cal[i + 1]
    t2 = cal[i + 2] if i + 2 < len(cal) else None
    pool, gaps_all = [], []
    for m in bars.values():
        b, b1, x = m.get(T), m.get(p1), m.get(t1)
        if b and x:
            gaps_all.append((x[0] / b[3] - 1) * 100)
        if not (b and b1 and x and m.get(p2) and m.get(cal[i - 3])):
            continue
        c, c1, c2, c3 = b[3], b1[3], m[p2][3], m[cal[i - 3]][3]
        if not (c >= _zt(c1) - 0.005 and (c1 / c2 - 1) * 100 < 9.8 and (c2 / c3 - 1) * 100 < 9.8):
            continue
        z1 = _zt(c)
        r = {"gap": (x[0] / c - 1) * 100, "chg": (x[3] / c - 1) * 100,
             "sealed": x[3] >= z1 - 0.005, "touched": x[1] >= z1 - 0.005, "yizi": x[0] >= z1 - 0.005}
        y = m.get(t2) if t2 else None
        if r["touched"] and not r["yizi"] and y:          # 可扫板成交（剔开盘即一字买不进）
            r["board"] = (y[0] / z1 - 1) * 100
        pool.append(r)
    if not pool:
        return {}
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    br = [r["board"] for r in pool if "board" in r]
    gold = [r for r in pool if 4.5 <= r["gap"] <= 7]
    gbr = [r["board"] for r in gold if "board" in r]
    return {
        "mktGap1": statistics.median(gaps_all), "poolGap1": mean([r["gap"] for r in pool]),
        "y_n": len(pool), "y_promo": mean([r["sealed"] for r in pool]) * 100,
        "y_big": mean([r["chg"] <= -5 for r in pool]) * 100, "y_chg": mean([r["chg"] for r in pool]),
        "y_boardN": len(br), "y_board": mean(br), "y_boardWin": mean([v > 0 for v in br]) * 100 if br else None,
        "y_goldN": len(gold), "y_goldPromo": mean([r["sealed"] for r in gold]) * 100 if gold else None,
        "y_goldBoard": mean(gbr), "y_goldBoardN": len(gbr),
    }


days = []
for i in range(4, len(cal) - 2):
    f = regime_features(bars, cal, cal[i])
    if f:
        f.update(outcome(cal[i]))
        days.append(f)

import pandas as pd
D = pd.DataFrame(days)
D.to_pickle(OUT)
pd.set_option("display.width", 250); pd.set_option("display.float_format", "{:.1f}".format)
print(len(D), "天"); print(D.tail(8).to_string())
