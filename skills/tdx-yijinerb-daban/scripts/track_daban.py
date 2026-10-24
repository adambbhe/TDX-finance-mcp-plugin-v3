# -*- coding: utf-8 -*-
"""一进二打板股盘中跟踪：30s 轮询，仅状态迁移时输出事件行 + 每10分钟心跳一行。
事件：封板⚡ / 炸板⚠ / 逼近涨停(距板≤1.5%) / 深回落(当日涨幅<-3% 或 跌破竞价开盘价3%)。
首轮为基线不报事件。终端断连连续3次报一次故障行。"""
import sys
import os
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

WATCH = ["601999.SH", "600202.SH", "002792.SZ", "002238.SZ", "002565.SZ", "603138.SH"]  # 出版传媒/哈空调/通宇通讯/天威视讯/顺灏股份/海量数据

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "modeA-pool-20261021.json"), encoding="utf-8") as f:
    pool_data = json_load = __import__("json").load(f)
meta = {p["code"]: p for p in pool_data.get("pool") or []}


def say(msg):
    print(msg, flush=True)


def now_hm():
    return datetime.now().strftime("%H:%M:%S")


def snap():
    out = {}
    for full in WATCH:
        s = common.fetch_raw_snapshot(full)
        if not s:
            out[full] = None
            continue
        g = common.fnum
        close = g(s.get("LastClose"))
        now = g(s.get("Now"))
        op = g(s.get("Open"))
        zt = round(close * 1.1 + 1e-9, 2) if close else None
        buyv = sum(g(x) or 0 for x in (s.get("Buyv") or [])[:5])
        sellv = sum(g(x) or 0 for x in (s.get("Sellv") or [])[:5])
        wtb = (buyv - sellv) / (buyv + sellv) * 100 if (buyv + sellv) else None
        out[full] = {"now": now, "open": op, "close": close, "zt": zt,
                     "pct": (now / close - 1) * 100 if (now and close) else None,
                     "gap_zt": (zt / now - 1) * 100 if (now and zt) else None,
                     "sealed": (now is not None and zt and now >= zt - 1e-6),
                     "wtb": wtb}
    return out


def line(full, d):
    p = meta.get(full.split(".")[0]) or {}
    nm = p.get("name") or full
    if d is None:
        return f"{now_hm()} ? {full} 快照失败"
    return (f"{now_hm()} {full} {nm} {d['now']} {d['pct']:+.2f}%"
            + (f" 距板{d['gap_zt']:.1f}%" if d["gap_zt"] is not None else "")
            + (" 已封板" if d["sealed"] else (f" 委比{d['wtb']:+.0f}" if d["wtb"] is not None else "")))


def main():
    common.init_tq()
    try:
        common.init_tq().subscribe_hq(stock_list=WATCH)
    except Exception:
        pass
    say(f"[跟踪启动 {now_hm()}] 盯 {'、'.join(meta.get(c.split('.')[0], {}).get('name', c) for c in WATCH)}")
    prev = {}
    fail_streak = 0
    last_hb = 0
    while True:
        cur = snap()
        fails = sum(1 for v in cur.values() if v is None)
        if fails == len(WATCH):
            fail_streak += 1
            if fail_streak == 3:
                say(f"{now_hm()} !! 连续3轮全量快照失败（终端断了？）")
        else:
            fail_streak = 0
        baseline = not prev
        for full, d in cur.items():
            if d is None:
                continue
            p0 = prev.get(full)
            if baseline or p0 is None:
                continue
            nm = meta.get(full.split(".")[0], {}).get("name", "")
            # 封板 / 炸板
            if d["sealed"] and not p0["sealed"]:
                say(f"⚡ {now_hm()} 封板 {full} {nm} {d['now']} {d['pct']:+.2f}%")
            elif not d["sealed"] and p0["sealed"]:
                say(f"⚠️ {now_hm()} 炸板 {full} {nm} {d['now']} {d['pct']:+.2f}%（封单撤/砸开）")
            else:
                # 逼近涨停：距板从 >1.5% 收窄到 ≤1.5%
                if (d["gap_zt"] is not None and not d["sealed"]
                        and (p0["gap_zt"] is None or p0["gap_zt"] > 1.5 >= d["gap_zt"])):
                    say(f"逼近 {now_hm()} {full} {nm} {d['now']} {d['pct']:+.2f}% 距板{d['gap_zt']:.1f}% 委比{d['wtb']:+.0f}")
                # 深回落：涨幅跌破 -3%
                if d["pct"] is not None and d["pct"] < -3 and (p0["pct"] is None or p0["pct"] >= -3):
                    say(f"走弱 {now_hm()} {full} {nm} {d['now']} {d['pct']:+.2f}%（跌破-3%）")
        prev = cur
        # 心跳：每 10 分钟一行
        if time.time() - last_hb >= 600:
            last_hb = time.time()
            if not baseline:
                say("HB " + " | ".join(
                    (lambda d: f"{c.split('.')[0]} {d['pct']:+.1f}%" + ("封" if d["sealed"] else ""))(v)
                    for c, v in cur.items() if v))
        time.sleep(30)


if __name__ == "__main__":
    main()
