# -*- coding: utf-8 -*-
"""一进二打板 · 模式A（盘后建监测池）· 云端通道版（tdx-finance-mcp 同源，无需本地终端）。

运行：py -3.13 run_modeA_cloud.py [--top=20]
数据源（全部 TQLEX 后端，token 同 .mcp.json / TDX_API_TOKEN 环境变量）：
  - 涨停池+封板明细+涨停原因：tdx_screener 同源路由 JNLPSE:wendaQuery（"涨停"，翻页）
    ——自带 首封时间/开板次数/封单额/最大封单额/封成比/板型/几天几板/涨停原因，字段比本地 ZDT 全
  - 首板日K验证：TdxShare.PBFXT（前复权 6 根）
  - 流通市值（封流比）：TdxShare.PBHQInfo（ExtInfo.ZSZ×LTGB/ZGB）
产出：modeA-pool.json / modeA-features.csv / modeA-result.md（同构本地版，modeB 可读）
差异：市场环境仅 涨停/跌停 家数（云端无全A截面），regime 其余项 N/A；闸门 GATE_DT 照用。"""
import io
import json
import os
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import (GATE_DT, GATE_POOL_GAP, deduce_board_type, fmt_yi, fresh_first_board_check,
                     lianban_from_closes, norm_zt_time, num, pct_str, quality_score,
                     regime_label, to_feature_csv, tradable)

ENDPOINT = "http://tdxhub.icfqs.com:7615/TQLEX"
TOP = 20
for a in sys.argv[1:]:
    if a.startswith("--top="):
        TOP = int(a.split("=", 1)[1])


def token():
    for key in ("TDX_API_TOKEN", "TDX_API_KEY"):
        v = os.environ.get(key)
        if v:
            return v
    for start in (os.getcwd(), os.path.dirname(os.path.abspath(__file__))):
        cand = start
        for _ in range(7):
            p = os.path.join(cand, ".mcp.json")
            try:
                tok = (json.load(open(p, encoding="utf-8")).get("mcpServers", {})
                       .get("tdx-finance-mcp", {}).get("env", {}).get("TDX_API_TOKEN"))
                if tok:
                    return tok
            except Exception:
                pass
            cand = os.path.join(cand, "..")
    raise SystemExit("[cloud] 未找到 token（TDX_API_TOKEN 环境变量或 .mcp.json）")


def post(entry, body):
    req = urllib.request.Request(f"{ENDPOINT}?Entry={entry}", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "token": token()}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def screener(query, page=1, size=20):
    """JNLPSE:wendaQuery：请求为顶层数组，响应 [metaRow, headerRow, formatRow, ...dataRow]。"""
    resp = post("JNLPSE:wendaQuery",
                [{"message": query, "rang": "AG", "pageNo": str(page), "pageSize": str(size)}])
    if not isinstance(resp, list) or len(resp) < 3:
        return [], 0
    meta_row = resp[0]
    if not isinstance(meta_row, list) or len(meta_row) < 5:
        return [], 0
    total = int(num(meta_row[2]) or 0)
    if int(num(meta_row[0]) or 0) != 0:
        return [], 0
    headers = [str(h) for h in resp[1]]
    rows = []
    for raw in resp[3:]:
        if not isinstance(raw, list):
            continue
        rows.append({h: raw[i] for i, h in enumerate(headers)})
    return rows, total


def screener_all(query, hard_size=20, max_pages=12):
    rows, total = [], 0
    for page in range(1, max_pages + 1):
        data, total = screener(query, page, hard_size)
        if not data:
            break
        rows.extend(data)
        if len(rows) >= total:
            break
    return rows, total


def kline_closes(base, setcode, want=6):
    resp = post("TdxShare.PBFXT", {"Head": {"Target": 0, "CharSet": "UTF8"},
        "Code": base, "Setcode": int(setcode), "Period": 4, "Startxh": 0,
        "WantNum": want, "TQFlag": 11, "MPData": 0, "HasAttachInfo": 0,
        "HasLtgb": 0, "ForRefresh": 0, "HasIpoPrice": 0})
    bars = []
    for b in resp.get("ListItem") or []:
        it = b.get("Item") or []
        if len(it) >= 6:
            try:
                bars.append((str(it[0]), float(it[5])))
            except (TypeError, ValueError):
                pass
    bars.sort(key=lambda x: x[0])
    return [c for _, c in bars]


def float_cap_yuan(base, setcode, now):
    resp = post("TdxShare.PBHQInfo", {"Head": {"Target": "0", "CharSet": "UTF8"},
        "Code": base, "Setcode": int(setcode), "HasHQInfo": "1", "HasExtInfo": "1",
        "BspNum": 0, "HasProInfo": "0", "HasCalcInfo": "0", "HasCwInfo": "0", "HasStatInfo": "0"})
    ext = resp.get("ExtInfo") or {}
    zgb, ltgb, zsz = num(ext.get("ZGB")), num(ext.get("LTGB")), num(ext.get("ZSZ"))
    if zgb and ltgb and zsz and zgb > 0:
        return zsz * ltgb / zgb
    flt = num(ext.get("FreeLtgb"))
    if flt and now:
        return flt * 1e4 * now   # FreeLtgb 万股
    return None


def main():
    out = ["# 一进二 模式A 监测池（盘后建池 · 云端通道）"]
    rows, zt_total = screener_all("涨停")
    if not rows:
        out.append("未取得涨停清单（云端 screener 无返回；可能非交易日）。")
        return finish(out)
    date_key = (rows[0].get("发生日期") or "").replace(".", "") or "19700101"
    os.makedirs(os.path.join("history", date_key), exist_ok=True)
    out.append(f"涨停清单（云端 screener「涨停」）：共 {zt_total} 条，数据日 **{date_key}**（归档 history/{date_key}/）。\n")

    # 只留主板 10%：涨跌幅 ~10%（20cm/30cm 剔除），连续涨停天数=1 为当日首板候选；默认剔 ST
    cand = []
    for d in rows:
        chg = num(d.get("chg"))
        lian = num(d.get("连续涨停天数"))
        if chg is None or not (9.7 <= chg <= 10.6) or lian != 1:
            continue
        if "ST" in str(d.get("sec_name") or "").upper():
            continue
        cand.append(d)
    n_st = sum(1 for d in rows if "ST" in str(d.get("sec_name") or "").upper())
    out.append(f"主板 10% + 连板数=1 + 剔ST 候选：{len(cand)} 只"
               f"（剔除 20cm/连板/非主板/ST {len(rows) - len(cand)} 只，其中 ST {n_st} 只）。\n")

    def build(d):
        base = str(d.get("sec_code") or "")
        mkt = str(d.get("market") or "")
        setcode = "1" if mkt == "1" else "0"
        full = f"{base}.{'SH' if mkt == '1' else 'SZ'}"
        try:
            closes = kline_closes(base, setcode)
        except Exception as e:
            return None, f"{base}: K线失败 {e!r}"
        fb = fresh_first_board_check(closes)
        if not fb["ok"] or not fb["isFirst"]:
            return None, None                     # 连板/异动，静默剔除
        now = num(d.get("now_price"))
        fdje = num(d.get("封单金额0#"))            # 元
        zt_amt_w = num(d.get("涨停成交额(万)"))     # 万
        zt_amount = zt_amt_w * 1e4 if zt_amt_w else None
        max_fd_w = num(d.get("涨停最大封单额(万)"))
        fc = None
        try:
            fc = float_cap_yuan(base, setcode, now)
        except Exception:
            pass
        first_time = norm_zt_time(d.get("首次涨停时间"))
        open_cnt = num(d.get("涨停打开次数"))
        s = {
            "code": base, "name": d.get("sec_name") or "", "setcode": setcode,
            "chg": fb["today"], "todayChg": fb["today"],
            "firstTime": first_time, "lastTime": norm_zt_time(d.get("最近涨停时间")),
            "openCnt": open_cnt, "lianban": lianban_from_closes(closes),
            "boardType": str(d.get("板型") or ""), "theme": str(d.get("涨停原因") or ""),
            "reason": str(d.get("原因揭秘") or "")[:120],
            "fdje": fdje, "maxFdje": max_fd_w * 1e4 if max_fd_w else None,
            "ztAmount": zt_amount, "fengLiu": None, "floatCap": fc, "fcb": num(d.get("封成比")),
            "dataDate": date_key, "qNow": now, "close": now,
            "jiTianJiBan": str(d.get("几天几板") or ""),
        }
        s["fengLiu"] = (fdje / fc) if (fdje and fc) else None
        if s["fengLiu"] is None:
            yi = (fdje or 0) / 1e8
            s["fengLiu"] = None
        q = quality_score(s)
        if first_time == "09:25:00" and "一字" in s["boardType"]:
            s["tradable"] = "一字·次日多半买不进(仅监测)"
        else:
            s["tradable"] = "留打板空间·可参与"
        s.update({"qualityScore": q["score"], "score": q["score"], "notes": q["notes"],
                  "themeSource": "screener-reason", "fdjeSource": "screener-live"})
        return s, None

    pool, warns = [], []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(build, d): d for d in cand}
        for f in as_completed(futs):
            try:
                s, w = f.result()
            except Exception as e:
                warns.append(f"{futs[f].get('sec_code')}: {e!r}")
                continue
            if w:
                warns.append(w)
            if s:
                pool.append(s)

    if not pool:
        out.append("无通过首板验证的标的。")
        return finish(out)
    pool.sort(key=lambda p: (-p["score"], -(p.get("fengLiu") or 0)))
    meta = {"date": date_key, "dataDate": date_key, "poolCount": len(pool),
            "regimeZtCount": zt_total, "scriptVersion": "3.4.0-cloud",
            "endpoint": ENDPOINT, "themeSource": "screener-reason",
            "zdtAvailable": True, "fdjeFilled": sum(1 for p in pool if p.get("fdje")),
            "regime": {"ztCount": zt_total, "dtCount": None}, "regimeLabel": "可观察(云端简化口径)"}
    with open("modeA-pool.json", "w", encoding="utf-8") as f:
        json.dump({**meta, "pool": pool}, f, ensure_ascii=False, indent=2)
    with open("modeA-features.csv", "w", encoding="utf-8-sig") as f:
        f.write(to_feature_csv(pool))
    try:
        with open(os.path.join("history", date_key, "modeA-pool.json"), "w", encoding="utf-8") as f:
            json.dump({**meta, "pool": pool}, f, ensure_ascii=False, indent=2)
    except OSError:
        pass

    dt_rows, dt_total = screener_all("跌停", max_pages=3)
    dt_count = dt_total if dt_rows else None
    out.append("## 盘后市场环境（云端简化口径）")
    out.append(f"- 涨停 {zt_total} 家 · **跌停 {dt_count if dt_count is not None else 'N/A'} 家** · "
               "炸板率/晋级率/最高连板：云端无全A截面，N/A（终端在线时以本地版为准）")
    out.append(f"- 盘后预判：**{'停做' if (dt_count or 0) >= GATE_DT else meta['regimeLabel']}**。"
               f"闸门：盘后跌停 ≥{GATE_DT} 家 → 次日停做；次日 9:25 看监测池竞价均高开，≤{GATE_POOL_GAP}% 停做。\n")
    out.append(f"\n## 次日竞价重点监测股（{min(TOP, len(pool))}/{len(pool)} 只通过首板验证）\n")
    out.append("| 代码 | 名称 | 涨幅% | 首封时间 | 封单金额 | 封流比 | 封成比 | 开板 | 板型 | 涨停原因(screener) | 质量分 | 可成交性 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for p in pool[:TOP]:
        bt = re.sub(r"\(.*?\)", "", str(p["boardType"] or "盘中板"))
        out.append(f"| {p['code']} | {p['name']} | {p['chg'] and round(p['chg'],1)} | {p['firstTime'] or 'N/A'} "
                   f"| {fmt_yi(p['fdje'])} | {pct_str(p['fengLiu'])} | {p['fcb'] and round(p['fcb'],1)} "
                   f"| {'N/A' if p['openCnt'] is None else p['openCnt']} | {bt} | {p['theme'] or 'N/A'} "
                   f"| {p['score']} | {p['tradable']} |")
    out.append("\n### 首选标的（封板质量前 3）")
    for p in pool[:3]:
        out.append(f"- **{p['code']} {p['name']}**（{p['score']}分）：{'、'.join(p['notes'])}。"
                   f"封流比 {pct_str(p['fengLiu'])}、开板 {'N/A' if p['openCnt'] is None else p['openCnt']} 次、"
                   f"封成比 {p['fcb'] and round(p['fcb'],1)}。涨停原因：{p['theme'] or 'N/A'}。")
    if warns:
        out.append(f"\n> 采集告警 {len(warns)} 条（前5）：{warns[:5]}")
    out.append("\n> 云端通道说明：涨停池/封板明细/涨停原因来自 screener 路由（84≈B007 口径±2，含 20cm 已剔除）；"
               "封流比分母为云端流通市值（比例法）。市场环境为简化口径，完整 regime 请终端在线跑本地版。"
               "\n> 次日 9:25-9:29 仍用 `run_modeB.py --channel cloud`（若已就绪）或本地版竞价定夺。")
    finish(out)


def finish(lines):
    md = "\n".join(lines) + "\n"
    with open("modeA-result.md", "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    print("\n[已写出] modeA-result.md / modeA-pool.json / modeA-features.csv（云端通道）")


if __name__ == "__main__":
    main()
