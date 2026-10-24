# -*- coding: utf-8 -*-
"""温氏股份 300498.SZ：OBV 明细核对（近12根）+ 实时快照。走 obv_ma_scan 同款 tqcenter 直连。"""
import io
import os
import sys

TQ_PATH = os.environ.get("TDX_TQ_PATH", r"D:\new_tdx_mock\PYPlugins\sys")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
if TQ_PATH not in sys.path:
    sys.path.insert(0, TQ_PATH)
from tqcenter import tq  # noqa: E402

tq.initialize(__file__)


def vals(line):
    out = []
    for item in line or []:
        raw = item.get("Value") if isinstance(item, dict) else item
        try:
            out.append(float(raw))
        except (TypeError, ValueError):
            out.append(None)
    return out


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


CODE = "300498.SZ"

# 1) OBV 明细（与扫描器同口径：count=250, dividend_type=1, M=30）
res = tq.formula_process_mul_zb(formula_name="OBV", formula_arg="30",
                                stock_list=[CODE], return_count=12, return_date=True,
                                stock_period="1d", count=250, dividend_type=1, xsflag=2)
d = res.get(CODE) if isinstance(res, dict) else None
print("=== OBV 明细（近12根，正序）===")
if isinstance(d, dict):
    for k, v in d.items():
        if isinstance(v, dict):
            for kk, vv in v.items():
                items = vv if isinstance(vv, list) else []
                dates = [it.get("Date") if isinstance(it, dict) else "" for it in items]
                print(k, kk, ":", list(zip(dates, vals(items))))
        else:
            print(k, ":", v)
else:
    print("返回异常:", res)

# 2) 日K 近12根（不复权核对量价）
md = tq.get_market_data(stock_list=[CODE], period="1d", count=12, dividend_type="none",
                        field_list=["Open", "Close", "Volume", "Amount"])
print("\n=== 日K 近12根 ===")
try:
    for f in ["Open", "Close", "Volume", "Amount"]:
        df = (md or {}).get(f)
        if df is None:
            continue
        col = df[CODE]
        idx = list(df.index)
        for i, dt in enumerate(idx):
            if f == "Open":
                print(str(dt)[:10], end=" ")
            v = col.iloc[i]
            if f == "Amount":
                print(f"额={float(v)/1e4:.2f}亿", end="  ")
            elif f == "Volume":
                print(f"V={float(v):.0f}手", end=" ")
            elif f == "Close":
                print(f"C={float(v):.2f}", end=" ")
        print()
except Exception as e:
    print("K线解析失败:", e)

# 3) 实时快照
s = tq.get_market_snapshot(stock_code=CODE)
snap = s.get("data") if isinstance(s, dict) and "data" in s else s
print("\n=== 实时快照 ===")
if isinstance(snap, dict):
    now, close = fnum(snap.get("Now")), fnum(snap.get("LastClose"))
    print(f"Now={snap.get('Now')} 昨收={snap.get('LastClose')} 开={snap.get('Open')} "
          f"高={snap.get('Max')} 低={snap.get('Min')} 均价={snap.get('Average')} 现量={snap.get('NowVol')}")
    if now and close:
        print(f"现价 {now} ({(now/close-1)*100:+.2f}%)")
    bv = sum(fnum(x) or 0 for x in (snap.get("Buyv") or [])[:5])
    sv = sum(fnum(x) or 0 for x in (snap.get("Sellv") or [])[:5])
    if bv + sv:
        print(f"五档委比 {(bv-sv)/(bv+sv)*100:+.0f}%  内外盘 {snap.get('Inside')}/{snap.get('Outside')}")
else:
    print("快照异常:", s)
