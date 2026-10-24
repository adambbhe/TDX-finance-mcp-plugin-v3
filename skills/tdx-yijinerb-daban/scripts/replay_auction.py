# -*- coding: utf-8 -*-
"""临时脚本：用真竞价价(今日Open=9:25撮合价)还原竞价评分，并报当前盘面状态。
- openPct = Open/昨收 精确还原竞价高开（竞价窗口已过，OrderBook委比不可还原→取当前快照近似并标注）
- sealed: Now>=涨停价 → 已封板；vs Open 的回撤提示
"""
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import auction_score, cluster_position, tradable_b
import common

POOLF = "modeA-pool-20261021.json"

with open(POOLF, encoding="utf-8") as f:
    pool_data = json.load(f)
pool = pool_data.get("pool") or []

rows = []
for s in pool:
    code, sc = s["code"], s.get("setcode")
    q = common.fetch_bid_quote(common.full_code(code, sc))   # 含 open/openPct/now/kaiPct/wtb/ztPrice
    if not q.get("ok"):
        print(f"!! {code} 快照失败")
        continue
    # 还原：kaiPct←openPct（真竞价高开）；wtb 保留当前簿（近似，标注）
    qa = dict(q)
    qa["kaiPct"] = q.get("openPct")
    aud = auction_score(qa)
    base = round(0.45 * (s.get("qualityScore") or 0) + 0.45 * aud["score"])
    sealed = (q.get("now") is not None and q.get("ztPrice") and q["now"] >= q["ztPrice"] - 1e-6)
    rows.append({**s, "qa": qa, "q": q, "auction": aud["score"], "auctionNotes": aud["notes"],
                 "base": base, "sealed": sealed,
                 "nowPct": q.get("kaiPct"), "openPct": q.get("openPct")})

cluster_position(rows)
for r in rows:
    r["final"] = min(100, r["base"] + r["posBonus"])

playable = sorted([r for r in rows if str(tradable_b(r["qa"])).startswith("可参与")], key=lambda r: -r["final"])
others = sorted([r for r in rows if not str(tradable_b(r["qa"])).startswith("可参与")], key=lambda r: -r["final"])

print("=== 真竞价还原排序（openPct=9:25撮合价高开，wtb=当前盘口近似）===")
print("| 代码 | 名称 | 竞价高开% | 现价% | 状态 | 委比(现) | 身位 | 竞价分 | 综合 |")
for r in playable + others:
    st = "已封板" if r["sealed"] else ("高于开盘" if (r["nowPct"] or 0) > (r["openPct"] or 0) else "低于开盘")
    print(f"| {r['code']} | {r['name']} | {r['openPct'] and round(r['openPct'],2)} | {r['nowPct'] and round(r['nowPct'],2)} "
          f"| {st} | {r['q']['wtb'] and round(r['q']['wtb'])} | {r.get('hotTheme')}/{r.get('position')} "
          f"| {r['auction']} | {r['final']} |")
print()
print("前3细节：")
for r in (playable[:3]):
    print(f"  {r['code']} {r['name']} 综合{r['final']} 竞价分{r['auction']} notes={r['auctionNotes']} "
          f"open={r['q']['open']} now={r['q']['now']} zt={r['q']['ztPrice']}")
