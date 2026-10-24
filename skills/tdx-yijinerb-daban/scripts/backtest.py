# -*- coding: utf-8 -*-
"""一进二打板 · 回测/阈值校准器 · 本地通道版
读取 history/<YYYYMMDD>/modeA-pool.json，用本地日K回补 T+1/T+2/T+3 三日窗口，
按特征分档统计成功率与 T+1 制度下真实持仓收益。
运行：py -3.13 backtest.py
输出：backtest-report.md / backtest-samples.json / backtest-samples.csv"""
import csv
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import (FEATURE_COLS, OUTCOME_COLS, B, aggregate, derive_window)
import common


def main():
    common.init_tq()
    if not os.path.isdir("history"):
        print("没有 history/ 目录，先跑几天 run_modeA.py 累积数据。")
        sys.exit(1)
    days = sorted(d for d in os.listdir("history") if re.match(r"^\d{8}$", d))
    if not days:
        print("history/ 下没有 YYYYMMDD 数据日，先跑 run_modeA.py。")
        sys.exit(1)

    # 收集全部样本 (day, stock)；先汇总 codes 批量拉日K
    jobs = []
    for day in days:
        pf = os.path.join("history", day, "modeA-pool.json")
        if not os.path.exists(pf):
            continue
        with open(pf, encoding="utf-8") as f:
            pool = json.load(f).get("pool") or []
        print(f"回测 {day}：{len(pool)} 只首板...")
        for s in pool:
            jobs.append((day, s))
    if not jobs:
        print("history/ 中无 modeA-pool.json 样本。")
        sys.exit(1)

    codes = sorted({common.full_code(s["code"], s.get("setcode")) for _, s in jobs})
    klines = common.fetch_klines(codes, count=80)

    records = []
    skipped = 0
    for day, s in jobs:
        kl = klines.get(common.full_code(s["code"], s.get("setcode"))) or {}
        dates, o, h, l, c = kl.get("dates") or [], kl.get("open") or [], kl.get("high") or [], kl.get("low") or [], kl.get("close") or []
        if day not in dates:
            skipped += 1
            continue
        i = dates.index(day)
        if i + 1 >= len(dates):
            skipped += 1
            continue
        ohlc = lambda k: ({"open": o[k], "high": h[k], "low": l[k], "close": c[k]} if k < len(dates) and o[k] is not None else None)
        w = derive_window(ohlc(i), ohlc(i + 1), ohlc(i + 2) if i + 2 < len(dates) else None,
                          ohlc(i + 3) if i + 3 < len(dates) else None)
        if not w:
            skipped += 1
            continue
        feat = {k: v for k, v in s.items() if k != "notes"}
        records.append({"day": day, **feat, **w})

    if not records:
        print(f"无可用样本（{skipped} 只次日结果未生成或未匹配）。")
        sys.exit(1)

    out = ["# 一进二 阈值回测报告",
           f"样本：{len(records)} 只（覆盖 {len(days)} 个数据日，跳过 {skipped} 只无次日结果）　运行 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"]
    overall = sum(1 for r in records if r["sealed"]) / len(records)
    out.append(f"整体一进二成功率（封板率）：**{overall * 100:.1f}%**　"
               f"平均次日涨幅：{sum(r['chg'] or 0 for r in records) / len(records):.2f}%\n")

    feats = [["封流比", "fengLiu", B.fengLiu], ["封成比", "fcb", B.fcb], ["首封时间", "firstTime", B.firstTime],
             ["开板次数", "openCnt", B.openCnt], ["板型", "boardType", B.board], ["质量分", "qualityScore", B.quality]]
    for label, key, fn in feats:
        out.append(f"## 按 {label} 分档")
        out.append("| 档位 | 样本 | 一进二成功率 | 触板率 | 平均次日涨幅 |")
        out.append("|---|---|---|---|---|")
        for r in aggregate(records, key, fn):
            out.append(f"| {r['bucket']} | {r['n']} | {r['sealRate'] * 100:.1f}% | {r['touchRate'] * 100:.1f}% | {r['avgChg']:.2f}% |")
        out.append("")
    out.append("> 看每个特征**各档位成功率是否单调拉开**：拉得开=该阈值有区分度，可保留/强化；几乎一样=该档位无效，需调边界或降权。")

    with_t2 = [r for r in records if not r["t2_pending"] and r["t2_gap"] is not None]
    if with_t2:
        mean = lambda a: sum(a) / len(a)
        med = lambda a: sorted(a)[len(a) // 2] if len(a) % 2 else (sorted(a)[len(a) // 2 - 1] + sorted(a)[len(a) // 2]) / 2
        ple = lambda a, th: sum(1 for x in a if x <= th) / len(a) * 100
        win = lambda a: sum(1 for x in a if x > 0) / len(a) * 100
        gaps = [r["t2_gap"] for r in with_t2]
        crets = [r["t2_close_ret"] for r in with_t2]
        out.append("## T+1 制度下真实持仓收益（买入日 T+1 → 卖出日 T+2）")
        out.append(f"> 成本以 T+1 收盘价近似（扫板买在涨停）。T+2 已发生样本 {len(with_t2)} 只（另 {len(records) - len(with_t2)} 只 T+2 未发生/待补）。\n")
        out.append("| 卖出方式 | 均值 | 中位 | 胜率(>0) | ≤-3% 占比 | ≤-5% 占比 |")
        out.append("|---|---|---|---|---|---|")
        out.append(f"| 次日开盘卖(=隔夜跳空) | {mean(gaps):.2f}% | {med(gaps):.2f}% | {win(gaps):.1f}% | {ple(gaps, -3):.1f}% | {ple(gaps, -5):.1f}% |")
        out.append(f"| 次日收盘卖 | {mean(crets):.2f}% | {med(crets):.2f}% | {win(crets):.1f}% | {ple(crets, -3):.1f}% | {ple(crets, -5):.1f}% |\n")
        seal = [r for r in with_t2 if r["t1_sealed"]]
        nos = [r for r in with_t2 if not r["t1_sealed"]]
        out.append("### 按 T+1 是否封二板 分组的「次日开盘卖」收益")
        out.append("| T+1 状态 | 样本 | 均值 | 中位 | ≤-5% 占比 |")
        out.append("|---|---|---|---|---|")
        for lab, rs in [["封二板过夜", seal], ["未封(弱)", nos]]:
            if not rs:
                continue
            g = [r["t2_gap"] for r in rs]
            out.append(f"| {lab} | {len(rs)} | {mean(g):.2f}% | {med(g):.2f}% | {ple(g, -5):.1f}% |")
        out.append("\n> 用「次日开盘卖」列的分位数定 **T+2 止损阈值**：若 ≤-5% 占比高，说明隔夜跳空风险大，应下调仓位或收紧次日止损。\n")
    else:
        out.append("## T+1 制度下真实持仓收益\n> 暂无 T+2 已发生样本（多为最近数据日，次日尚未产生）。累积几日后重跑即可。\n")

    # CSV 导出（与原版列序一致）
    csv_cols = ["day"] + [c for c in FEATURE_COLS if c != "dataDate"] + OUTCOME_COLS
    with open("backtest-samples.csv", "w", encoding="utf-8-sig", newline="") as f:
        wtr = csv.writer(f)
        wtr.writerow(csv_cols)
        for r in records:
            wtr.writerow([("" if r.get(col) is None else r.get(col)) for col in csv_cols])

    md = "\n".join(out) + "\n"
    with open("backtest-report.md", "w", encoding="utf-8") as f:
        f.write(md)
    with open("backtest-samples.json", "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    print(md)
    print("[已写出] backtest-report.md、backtest-samples.json、backtest-samples.csv")


if __name__ == "__main__":
    main()
