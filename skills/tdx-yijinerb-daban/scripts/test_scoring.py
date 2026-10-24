# -*- coding: utf-8 -*-
"""离线逻辑测试（无需联网、不连终端）：移植自原 test-modeA/B/backtest.mjs 的真实样本断言。
运行：py -3.13 test_scoring.py"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import (B, auction_score, aggregate, close_bid_seal, cluster_position, deduce_board_type, derive_window,
                     fresh_first_board_check, lianban_from_closes, norm_zt_time, quality_score, regime_features,
                     regime_gate, tradable_b)

PASS = FAIL = 0


def ok(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ✓", msg)
    else:
        FAIL += 1
        print("  ✗ FAIL", msg)


print("== 测试1：norm_zt_time（ZDT 时间归一）==")
ok(norm_zt_time("92500") == "09:25:00", "92500 → 09:25:00")
ok(norm_zt_time("09:25:00") == "09:25:00", "原格式保留")
ok(norm_zt_time("0") is None and norm_zt_time("") is None and norm_zt_time(None) is None, "0/空/None → None")

print("\n== 测试2：首板验证 / 连板天数（真实 6/18 样本 002167 形状）==")
# 东方锆业 6/13-6/18 收盘（首板日 6/18 +10.03%，前两日未涨停）
closes = [5.10, 5.15, 5.20, 5.12, 5.21, 5.21 * 1.1]
fb = fresh_first_board_check(closes)
ok(fb["ok"] and fb["isFirst"] and abs(fb["today"] - 10.0) < 0.1, "首板：当日+10%，前两日未涨停")
ok(lianban_from_closes(closes) == 1, "连板天数=1（首板）")
closes2 = closes[:-1] + [closes[-1], closes[-1] * 1.1]
ok(lianban_from_closes(closes2) == 2, "连续两日涨停 → 2 板")
fb2 = fresh_first_board_check(closes2)
ok(not fb2["isFirst"], "二板不是首板")

print("\n== 测试3：封流比计算（002167 东方锆业 真实值）==")
fdje = 417904100.0        # 封单金额
float_cap = 12238040100.0  # 流通市值(CALTZ)
feng_liu = fdje / float_cap
ok(abs(feng_liu - 0.03415) < 0.0005, f"封流比≈3.41%（实测 {feng_liu:.5f}）")

print("\n== 测试4：封板质量评分（002167；v3.2.4=89 → v3.3.2 封成比四档=96）==")
s = {"firstTime": "09:25:00", "fengLiu": feng_liu, "fcb": 91.6184, "boardType": "一字板(涨停)",
     "openCnt": 0, "theme": "新材料.锂电池概念.医疗器械概念.燃料电池.稀有金属"}
q = quality_score(s)
print(f"   得分={q['score']}  明细=[{'、'.join(q['notes'])}]")
ok(q["score"] == 96, "40+早盘20+封流比≥1.5%18+封成比≥32 10+一字4+零开板0+题材4 = 96")
ok("封流比≥1.5%(极硬)" in q["notes"] and "封成比≥32(强)" in q["notes"]
   and any(n.startswith("零开板") for n in q["notes"]), "明细含封流比/封成比/开板三项")

print("\n== 测试4b：封成比四档 + 开板扣分（v3.3.2，219 样本回测）==")
base = {"firstTime": None, "fengLiu": None, "boardType": "", "theme": ""}
fq = lambda v: quality_score({**base, "fcb": v})["score"]
ok((fq(40), fq(20), fq(10), fq(5)) == (50, 46, 42, 40), "封成比 ≥32 +10 / 16-32 +6 / 8-16 +2 / <8 0")
oq = lambda n: quality_score({**base, "openCnt": n})["score"]
ok(oq(0) == oq(1) == oq(2) == 40, "开板 0/1/2 次不扣分")
ok(oq(3) == oq(11) == 36, "开板 ≥3 次轻扣 4（烂板护栏，不随次数累加）")

print("\n== 测试5：板型反推 deduceBoardType ==")
ok(deduce_board_type({"boardType": "换手板(涨停)", "openCnt": 2}, {"open": 9, "ztPrice": 11}) == "换手板(涨停)", "有板型→直接用")
ok(deduce_board_type({"boardType": "", "openCnt": 0}, {"open": 13.70, "ztPrice": 13.70}) == "一字板(涨停)", "空+0开板+顶格→一字板")
ok(deduce_board_type({"boardType": "", "openCnt": 0}, {"open": 14.89, "ztPrice": 16.23}) == "换手板(零开板)", "空+0开板+低开→换手板(零开板)")
ok(deduce_board_type({"boardType": "", "openCnt": 0}, {"open": 28.22, "ztPrice": 31.04}) == "换手板(零开板)", "603270 金帝股份→换手板(零开板)")
ok(deduce_board_type({"boardType": "", "openCnt": 1}, {"open": 13.70, "ztPrice": 13.70}) == "Ｔ字板(涨停)", "空+开板+顶格→T字板")
ok(deduce_board_type({"boardType": "", "openCnt": 3}, {"open": 9, "ztPrice": 11}) == "换手板(涨停)", "空+开板+低开→换手板")
ok(deduce_board_type({"boardType": "", "openCnt": 0}, {"open": None, "ztPrice": 11}) == "", "缺行情→保持空")

print("\n== 测试6：竞价评分 auctionScore ==")
a1 = auction_score({"kaiPct": 5.0, "lb": 4, "wtb": 60})
ok(a1["score"] == 100, "黄金高开5%+量比4+委比60 = 100")
a2 = auction_score({"kaiPct": 5.5, "lb": 2, "wtb": 10})
ok(a2["score"] == 80, "高开5.5%+量比2+委比10 = 80")
a3 = auction_score({"kaiPct": 1.0, "lb": 0.8, "wtb": -60})
ok(a3["score"] == 0, "高开不足+量比弱+委比弱 = 0")
a4 = auction_score({"kaiPct": 5.0, "lb": None, "wtb": 60})  # 本地通道量比缺失形态
ok(a4["score"] == 70, "量比缺失→该项跳过（45+25=70，本地通道竞价满分）")

print("\n== 测试7：可成交性 tradableB ==")
ok(tradable_b({"now": 11, "close": 10, "ztPrice": 11, "kaiPct": 10}) == "竞价顶一字·买不进(仅监测)", "顶一字→买不进")
ok(tradable_b({"now": 10.5, "close": 10, "ztPrice": 11, "kaiPct": 5}) == "可参与(黄金高开)", "高开5%→可参与黄金")
ok(tradable_b({"now": 10.1, "close": 10, "ztPrice": 11, "kaiPct": 1}) == "高开不足·弃", "高开1%→弃")

print("\n== 测试8：板块梯队/身位 clusterPosition ==")
items = [
    {"code": "a", "theme": "无人驾驶.人形机器人.机器人概念", "base": 80},
    {"code": "b", "theme": "人形机器人.高端装备.机器人概念", "base": 70},
    {"code": "c", "theme": "机器人概念.汽车零部件", "base": 60},
    {"code": "d", "theme": "水务.国企改革", "base": 50},
]
cluster_position(items)
by = {i["code"]: i for i in items}
print("   机器人组:", " ".join(f"{k}={by[k]['position']}" for k in "abc"), "| d:", by["d"]["position"])
ok(by["a"]["hotTheme"] == "机器人" and by["a"]["position"] == "龙头", "a=机器人龙头(base最高)")
ok(by["b"]["position"] == "卡位", "b=卡位")
ok(by["c"]["position"] == "跟风", "c=跟风")
ok(by["d"]["position"] == "独票", "d=独票(同题材仅1只)")
ok(by["a"]["posBonus"] == 15 and by["b"]["posBonus"] == -10 and by["c"]["posBonus"] == 2, "身位加分 龙头15/卡位-10/跟风2")

print("\n== 测试9：分档 B ==")
ok(B.fengLiu(0.02) == "≥1.5%" and B.fengLiu(0.01) == "0.8-1.5%" and B.fengLiu(0.006) == "0.4-0.8%" and B.fengLiu(0.002) == "<0.4%", "封流比4档(v3.2)")
ok(B.fcb(40) == "≥32" and B.fcb(20) == "16-32" and B.fcb(10) == "8-16" and B.fcb(5) == "<8", "封成比4档(v3.2)")
ok(B.firstTime("09:25:00") == "早盘(<09:40)" and B.firstTime("13:30:00") == "午后", "首封时间档")
ok(B.openCnt(0) == "0次" and B.openCnt(1) == "1次" and B.openCnt(3) == "≥2次", "开板次数档")
ok(B.board("一字板(涨停)") == "一字板" and B.board("换手板") == "换手板" and B.board("") == "盘中板", "板型档")
ok(B.quality(95) == "≥85" and B.quality(65) == "60-69" and B.quality(50) == "<60", "质量分档")

print("\n== 测试10：统计 aggregate ==")
recs = [{"fengLiu": 0.035, "sealed": True, "touched": True, "chg": 10},
        {"fengLiu": 0.035, "sealed": False, "touched": True, "chg": 3},
        {"fengLiu": 0.005, "sealed": False, "touched": False, "chg": -2}]
a = aggregate(recs, "fengLiu", B.fengLiu)
hi = next(x for x in a if x["bucket"] == "≥1.5%")
lo = next(x for x in a if x["bucket"] == "0.4-0.8%")
ok(hi["n"] == 2 and abs(hi["sealRate"] - 0.5) < 1e-9 and abs(hi["avgChg"] - 6.5) < 1e-9, "≥1.5%档: n=2 封板率50% 均涨6.5%")
ok(lo["n"] == 1 and lo["sealRate"] == 0 and lo["avgChg"] == -2, "0.4-0.8%档: n=1 封板率0% 均涨-2%")
ok(a[0]["bucket"] == "≥1.5%", "按封板率降序：高封流比在前")

print("\n== 测试11：三日窗口 deriveWindow（T+1/T+2/T+3 持仓收益）==")
T = {"close": 10}
t1 = {"open": 10.5, "high": 11, "low": 10.4, "close": 11}
t2 = {"open": 10.6, "high": 10.9, "low": 10.2, "close": 10.5}
t3 = {"open": 10.5, "high": 10.7, "low": 10.1, "close": 10.2}
w = derive_window(T, t1, t2, t3)
ok(abs(w["t1_chg"] - 10) < 1e-9 and w["t1_sealed"] and w["sealed"], "T+1 涨幅10%→封二板")
ok(w["entry"] == 11, "成本=T+1收盘")
ok(abs(w["t2_gap"] - (-3.6363636)) < 1e-4, "T+2 隔夜跳空(开盘卖)=-3.64%")
ok(abs(w["t2_close_ret"] - (-4.5454545)) < 1e-4, "T+2 收盘卖=-4.55%")
ok(not w["t2_pending"] and abs(w["t3_ret_fromT2"] - (-2.857142857)) < 1e-4, "T+3 延伸收益=-2.86%")
wp = derive_window(T, t1, None, None)
ok(wp["t2_pending"] and wp["t2_gap"] is None and wp["sealed"], "T+2 未发生→pending，T+1 仍有效")

print("\n== 测试12：ZDT 缺失 → 收盘买一封单补位 closeBidSeal（20260930 真实快照）==")
fd, sealed = close_bid_seal(9.70, 34866, 0, 9.70)            # 600072 中船科技 收盘封死
ok(sealed and abs(fd - 33820020) < 1, "买一=涨停价且卖一空→封单=34866手×100×9.70≈0.34亿")
fd, sealed = close_bid_seal(18.69, 296, 612, 18.70)          # 000668 荣丰控股 收盘未封
ok(sealed is False and fd == 0, "买一低于涨停价/卖一有挂单→未封住，封单0")
ok(close_bid_seal(None, None, None, 9.70) == (None, None), "缺五档→(None,None)，不臆造")

print("\n== 测试13：封成比单位（百分数，日K Amount 万元→元）==")
amount_yuan = 42485.32 * 1e4                                  # 600072 日K Amount=42485.32(万元)
fcb = 33820020 / amount_yuan * 100
ok(abs(fcb - 7.96) < 0.01, f"封成比=封单/成交额×100≈7.96%（实测 {fcb:.2f}），落在0-100量级而非数百")
ok(quality_score({"fcb": fcb})["notes"] == ["封成比<8(偏淘汰)"], "7.96<8→偏淘汰档")

print("\n== 测试14：市场环境特征 regimeFeatures（合成 600 只 × 5 日）==")
cal = ["d1", "d2", "d3", "d4", "d5"]
bars = {}
for k in range(600):                                   # 平盘填充，凑够 n≥500
    bars[f"x{k}"] = {d: (10, 10, 10, 10) for d in cal}
bars["first"] = {"d1": (10, 10, 10, 10), "d2": (10, 10, 10, 10), "d3": (10, 10, 10, 10), "d4": (10, 10, 10, 10), "d5": (10.5, 11, 10.5, 11)}
bars["zha"] = {d: (10, 10, 10, 10) for d in cal[:4]} | {"d5": (10, 11, 10, 10.5)}               # 触板未封
bars["dt"] = {d: (10, 10, 10, 10) for d in cal[:4]} | {"d5": (9, 9, 9, 9)}                       # 跌停
bars["lb3"] = {"d1": (10, 10, 10, 10), "d2": (11, 11, 11, 11), "d3": (12.1, 12.1, 12.1, 12.1),
               "d4": (13.31, 13.31, 13.31, 13.31), "d5": (14.64, 14.64, 14.64, 14.64)}           # 4 连板
bars["fp"] = {"d1": (10, 10, 10, 10), "d2": (10, 10, 10, 10), "d3": (10, 10, 10, 10), "d4": (11, 11, 11, 11), "d5": (11, 11.2, 10.5, 10.5)}  # 昨日首板今日未晋级
f = regime_features(bars, cal, "d5")
ok(f["ztCount"] == 2 and f["dtCount"] == 1, f"涨停2(首板+连板)/跌停1（实测 {f['ztCount']}/{f['dtCount']}）")
ok(abs(f["zhaRate"] - 100 / 3) < 0.01, "炸板率=1/3（触板3只封2只）")
ok(f["firstCount"] == 1 and f["height"] == 4, "今日首板1只；最高连板4")
ok(f["promoRate"] == 0 and abs(f["ytPrem"] - ((10.5 / 11 - 1) * 100 + (14.64 / 13.31 - 1) * 100) / 2) < 1e-6,
   "昨日首板晋级率0%；昨日涨停今日均涨=(fp,lb3)均值")
ok(regime_features(bars, cal, "d2") is None, "回看不足3日→None")

print("\n== 测试15：市场闸门 regimeGate（v3.3.3）==")
ok(regime_gate(8, 3.0)["stop"] and regime_gate(3, 1.3)["stop"], "跌停≥8 或 池均高开≤1.3% → 停做")
ok(not regime_gate(7, 1.31)["stop"] and regime_gate(7, 1.31)["checked"] == ["dt", "gap"], "跌停7+高开1.31% → 放行(两项都已判)")
g0 = regime_gate(None, 2.0)
ok(not g0["stop"] and g0["checked"] == ["gap"], "盘后数据缺失→只判竞价项，不臆造")

print(f"\n==== 结果：{PASS} 通过 / {FAIL} 失败 ====")
sys.exit(1 if FAIL else 0)
