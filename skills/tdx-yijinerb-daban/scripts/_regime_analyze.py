# -*- coding: utf-8 -*-
r"""读 %TEMP%\yjeb_regime_days.pkl：各情绪特征与次日一进二结果的关系（训练=前2/3，验证=后1/3）。"""
import os
import sys

import pandas as pd

pd.set_option("display.width", 250); pd.set_option("display.float_format", "{:.1f}".format)
D = pd.read_pickle(os.path.expandvars(r"%TEMP%\yjeb_regime_days.pkl")).reset_index(drop=True)
cut = int(len(D) * 2 / 3)
D["set"] = ["train" if i < cut else "test" for i in range(len(D))]
print(f"训练 {D.date[0]}~{D.date[cut-1]} ({cut}天)  验证 {D.date[cut]}~{D.date.iloc[-1]} ({len(D)-cut}天)")

FEATS = ["ztCount", "dtCount", "firstCount", "zhaRate", "upRatio", "ytPrem", "ytBig", "promoRate", "height",
         "mktGap1", "poolGap1"]
YS = ["y_promo", "y_big", "y_board"]


def trade_pnl(g):
    """逐笔加权：Σ(日均扫板收益×笔数)/Σ笔数。"""
    n = g.y_boardN.sum()
    return (g.y_board.fillna(0) * g.y_boardN).sum() / n if n else float("nan")


print("\n== Spearman 相关（训练 | 验证）==")
rows = []
for f in FEATS:
    r = {"feat": f}
    for s in ("train", "test"):
        g = D[D.set == s]
        for y in YS:
            r[f"{s}:{y}"] = g[f].rank().corr(g[y].rank())   # Spearman = 秩的 Pearson（免 scipy）
    rows.append(r)
print(pd.DataFrame(rows).set_index("feat").to_string(float_format="{:+.2f}".format))

print("\n== 三分位（阈值取自训练集）：次日晋级率 / 大面率 / 逐笔扫板→T+2开 ==")
for f in FEATS:
    q1, q2 = D[D.set == "train"][f].quantile([1 / 3, 2 / 3])
    lab = D[f].map(lambda v: "低" if v <= q1 else "中" if v <= q2 else "高")
    out = []
    for s in ("train", "test"):
        for b in ("低", "中", "高"):
            g = D[(D.set == s) & (lab == b)]
            out.append(f"{s[:2]}{b}:{g.y_promo.mean():4.1f}/{g.y_big.mean():4.1f}/{trade_pnl(g):+5.1f}(n{len(g)})")
    print(f"{f:10s} 切点[{q1:.1f},{q2:.1f}]  " + "  ".join(out))

if "--rules" not in sys.argv:
    sys.exit()


def gold_pnl(g):
    n = g.y_goldBoardN.sum()
    return (g.y_goldBoard.fillna(0) * g.y_goldBoardN).sum() / n if n else float("nan")


RULES = {
    "现行: 涨停<40停做": D.ztCount < 40,
    "池均高开≤1.0%停做": D.poolGap1 <= 1.0,
    "池均高开≤1.3%停做": D.poolGap1 <= 1.3,
    "池均高开≤1.5%停做": D.poolGap1 <= 1.5,
    "跌停≥8家停做": D.dtCount >= 8,
    "池均≤1.3% 或 跌停≥15": (D.poolGap1 <= 1.3) | (D.dtCount >= 15),
    "池均≤1.3% 或 上涨<25%": (D.poolGap1 <= 1.3) | (D.upRatio < 25),
    "池均≤1.3% 或 跌停≥8": (D.poolGap1 <= 1.3) | (D.dtCount >= 8),
    "池均≤1.0% 或 跌停≥10": (D.poolGap1 <= 1.0) | (D.dtCount >= 10),
}
print("\n== 停做规则对比：做的日子 vs 停的日子（晋级率/大面率/逐笔扫板→T+2开/黄金区逐笔）==")
for name, stop in RULES.items():
    line = [f"{name:22s}"]
    for s in ("train", "test"):
        m = D.set == s
        go, st = D[m & ~stop], D[m & stop]
        line.append(f"{s[:2]} 停{len(st):3d}天 | 做:{go.y_promo.mean():4.1f}/{go.y_big.mean():4.1f}/{trade_pnl(go):+5.2f}/{gold_pnl(go):+5.2f}"
                    f"  停:{st.y_promo.mean():4.1f}/{st.y_big.mean():4.1f}/{trade_pnl(st):+5.2f}/{gold_pnl(st):+5.2f}")
    print("  ".join(line))
base = {s: (D[D.set == s].y_promo.mean(), D[D.set == s].y_big.mean(), trade_pnl(D[D.set == s]), gold_pnl(D[D.set == s]))
        for s in ("train", "test")}
print("不设闸门基准:", {s: tuple(round(x, 2) for x in v) for s, v in base.items()})
