# -*- coding: utf-8 -*-
"""一进二打板 · 模式A（盘后建监测池）· 本地通道版
运行：py -3.13 run_modeA.py [--top=20]
产出：modeA-pool.json / modeA-features.csv / modeA-result.md（+ 归档 history/<日期>/）
前置：通达信 TQ 终端已启动。数据日=最近交易日。"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import (FEATURE_COLS, GATE_DT, GATE_POOL_GAP, aggregate, close_bid_seal, cluster_position, csv_esc,
                     deduce_board_type, fmt_yi, fresh_first_board_check, lianban_from_closes, norm_zt_time, num,
                     pct_str, quality_score, regime_label, to_feature_csv, tradable)
import common

TOP = 20
for a in sys.argv[1:]:
    if a.startswith("--top="):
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


def main():
    common.init_tq()
    out = ["# 一进二 模式A 监测池（盘后建池 · 本地通道）"]
    stocks = common.get_all_a_stocks()
    if not stocks:
        out.append("未取得沪深A股列表（终端未启动？）。")
        return finish(out)
    zt_codes = common.select_zt_codes(stocks)
    date_key = common.trading_date_key() or "19700101"
    ensure_hist(date_key)
    out.append(f"涨停清单（B007 全A选股）：共 {len(zt_codes)} 只，数据日 **{date_key}**（归档 history/{date_key}/）。\n")
    if not zt_codes:
        out.append("未取得涨停清单（见控制台；可能非交易日/终端缓存未更新，可盘后再跑）。")
        return finish(out)

    zdt = common.fetch_zdt_details(zt_codes)
    klines = common.fetch_klines(zt_codes, count=6)
    rg = common.market_regime(stocks, date_key) or {}

    pool = []
    for full in zt_codes:
        kl = klines.get(full) or {}
        closes = kl.get("close") or []
        fb = fresh_first_board_check(closes)
        if not fb["ok"] or not fb["isFirst"]:
            continue  # 仅当日首板
        z = zdt.get(full) or {}
        first_time = norm_zt_time(z.get("FirstTimeZT"))
        open_cnt = num(z.get("OpenTimesZT"))
        lianban = lianban_from_closes(closes)
        close_now = closes[-1] if closes else None
        amount = (kl.get("amount") or [None])[-1]   # 元
        s = {
            "code": common.pure_code(full), "name": stocks.get(full, ""),
            "setcode": "1" if full.endswith(".SH") else "0",
            "chg": fb["today"], "todayChg": fb["today"],
            "firstTime": first_time, "lastTime": norm_zt_time(z.get("LastTimeZT")),
            "openCnt": open_cnt, "lianban": lianban,
            "boardType": "", "theme": "", "reason": "",   # theme 稍后补概念近似
            # 封单金额在 dict 外计算（ZDT 最大封单量(手)×100×涨停价；缺失/全零保留 None）
            "fdje": None,
            "maxFdje": None, "ztAmount": amount,
            "fengLiu": None, "floatCap": None, "fcb": None,
            "dataDate": date_key,
        }
        if first_time is None:
            s["firstTime"] = None
        _fdvol = num(z.get("FDVolMaxZT"))
        if _fdvol and close_now:
            s["fdje"] = s["maxFdje"] = _fdvol * 100 * close_now  # 封单量(手)→金额
        qs = common.build_quote_snapshot(full)
        if qs:
            s.update({k: qs.get(k) for k in
                      ["floatCap", "qNow", "close", "open", "high", "low", "volume", "amount", "lb", "hsl",
                       "average", "inside", "outside", "wtb", "nowVol", "ztPrice", "dtPrice", "zsz", "ltgb", "cazaf"]})
        s["fdjeSource"] = "zdt-max" if s["fdje"] is not None else None
        if s["fdje"] is None and qs:
            # ZDT 缺失（节假日/盘后未更新）→ 收盘买一封单补位；口径为收盘封单而非盘中最大封单
            fd, sealed = close_bid_seal(qs.get("bid1p"), qs.get("bid1v"), qs.get("ask1v"), qs.get("ztPrice"))
            if fd is not None:
                s["fdje"] = fd
                s["fdjeSource"] = "close-bid1" if sealed else "close-unsealed"
        if first_time is None and open_cnt == 0:
            open_cnt = s["openCnt"] = None   # ZDT 全零 = 缺失，不当作"零开板"
        s["fengLiu"] = (s["fdje"] / s["floatCap"]) if (s["fdje"] is not None and s["floatCap"]) else None
        # 封成比 = 封单额 ÷ 成交额 × 100（百分数，对齐原接口口径，≥8 达标）
        s["fcb"] = (s["fdje"] / s["ztAmount"] * 100) if (s["fdje"] is not None and s["ztAmount"]) else None
        s["maxFdje"] = s["fdje"]  # 本地源单一封单口径
        s["boardType"] = deduce_board_type(s, qs)
        s["theme"] = common.get_concept_theme(full)  # 概念板块近似（原"涨停原因"本地无）
        q = quality_score(s)
        if s["fdjeSource"] == "close-unsealed":
            q["notes"].append("收盘未封住(买一不在涨停价/卖一有挂单)")
        elif s["fdjeSource"] == "close-bid1":
            q["notes"].append("封单=收盘买一补位(非盘中最大)")
        s.update({"qualityScore": q["score"], "score": q["score"], "notes": q["notes"],
                  "tradable": tradable(s), "todayChg": fb["today"], "themeSource": "concept-approx"})
        pool.append(s)

    if not pool:
        out.append("无通过首板验证的标的（可能非交易日/数据未更新）。")
        return finish(out)

    pool.sort(key=lambda p: (-p["score"], -(p.get("fengLiu") or 0)))
    # ZDT 当日缓存可用性检测：首封时间缺失比例过高（假期后/盘后数据未更新）→ 评分含近似成分
    n_ft = sum(1 for p in pool if p.get("firstTime"))
    n_fill = sum(1 for p in pool if str(p.get("fdjeSource") or "").startswith("close-"))
    zdt_warn = n_ft < len(pool) * 0.3
    meta = {"date": date_key, "dataDate": date_key, "generated": __import__("datetime").datetime.now().isoformat(),
            "regimeZtCount": len(zt_codes), "poolCount": len(pool), "scriptVersion": "3.3.3-local",
            "endpoint": "local-tqcenter", "themeSource": "concept-approx", "zdtAvailable": not zdt_warn,
            "fdjeFilled": n_fill, "regime": rg, "regimeLabel": regime_label(rg.get("dtCount"))}
    write_both("modeA-pool.json", json.dumps({**meta, "pool": pool}, ensure_ascii=False, indent=2))
    write_both("modeA-features.csv", to_feature_csv(pool))

    f1 = lambda v: "N/A" if v is None else f"{v:.1f}"
    out.append("## 盘后市场环境（全主板日K截面）")
    out.append(f"- 涨停 {rg.get('ztCount', 'N/A')} 家 · **跌停 {rg.get('dtCount', 'N/A')} 家** · 炸板率 {f1(rg.get('zhaRate'))}% · "
               f"上涨占比 {f1(rg.get('upRatio'))}% · 昨日首板今日晋级率 {f1(rg.get('promoRate'))}% · "
               f"昨日涨停今日均涨 {f1(rg.get('ytPrem'))}% · 最高连板 {rg.get('height', 'N/A')}")
    out.append(f"- 盘后预判：**{meta['regimeLabel']}**。闸门（v3.3.3 回测）：盘后跌停 ≥{GATE_DT} 家 → 次日停做；"
               f"否则次日 9:25 看监测池竞价均高开，≤{GATE_POOL_GAP}% 停做。涨停家数/炸板率/晋级率仅供参考（回测无预测力）。")

    if zdt_warn:
        out.append(f"\n> ⚠️ **ZDT 当日缓存不可用**（{len(pool) - n_ft}/{len(pool)} 只首封时间缺失）：多见于节假日后或盘后数据未更新。"
                   f"封单已用**收盘买一补位**（{n_fill} 只，口径=收盘封单而非盘中最大封单），封流比/封成比可用；"
                   "首封时间/开板次数仍缺，质量分封顶约 80——交易日盘后重跑可得完整评分。\n")

    out.append(f"\n## 次日竞价重点监测股（{min(TOP, len(pool))}/{len(pool)} 只通过首板验证）\n")
    out.append("| 代码 | 名称 | 涨幅% | 首封时间 | 封单金额 | 封流比 | 封成比 | 开板 | 板型 | 题材(概念近似) | 质量分 | 可成交性 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for p in pool[:TOP]:
        bt = re.sub(r"\(.*?\)", "", str(p["boardType"] or "盘中板"))
        out.append(f"| {p['code']} | {p['name']} | {p['chg'] and round(p['chg'],1)} | {p['firstTime'] or 'N/A'} "
                   f"| {fmt_yi(p['fdje'])} | {pct_str(p['fengLiu'])} | {p['fcb'] and round(p['fcb'],1)} | {'N/A' if p['openCnt'] is None else p['openCnt']} "
                   f"| {bt} | {p['theme'] or 'N/A'} | {p['score']} | {p['tradable']} |")
    out.append("\n### 首选标的（封板质量前 3）")
    for p in pool[:3]:
        out.append(f"- **{p['code']} {p['name']}**（{p['score']}分）：{'、'.join(p['notes'])}。"
                   f"封流比 {pct_str(p['fengLiu'])}、开板 {'N/A' if p['openCnt'] is None else p['openCnt']} 次、封成比 {p['fcb'] and round(p['fcb'],1)}。题材(近似)：{p['theme'] or 'N/A'}。")
    out.append("\n> 本地通道说明：题材为概念板块近似（原涨停原因接口本地无）；量比字段缺失时竞价评分自动降级。"
               "\n> 次日 9:25-9:29 运行 `py -3.13 scripts/run_modeB.py` 对本清单逐只取竞价定夺；弱势退潮则停做。")
    finish(out)


def finish(lines):
    md = "\n".join(lines) + "\n"
    write_both("modeA-result.md", md)
    print(md)
    print(f"\n[已写出] modeA-result.md / modeA-pool.json / modeA-features.csv（UTF-8）"
          f"{f'，并归档至 {HIST}/' if HIST else ''}")


if __name__ == "__main__":
    main()
