# 纯标准库读取 xlsx → 每个 sheet 导出 CSV（UTF-8 BOM）。环境无 openpyxl 时使用。
# 用法：py -3.13 _xlsx_read.py <xlsx> <输出目录>    （_backfill_xlsx.py 读 %TEMP%\xlsx_dump）
import csv, os, re, sys, zipfile
import xml.etree.ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
src = sys.argv[1]
out_dir = sys.argv[2]
os.makedirs(out_dir, exist_ok=True)
z = zipfile.ZipFile(src)

shared = []
if "xl/sharedStrings.xml" in z.namelist():
    for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
        shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))

wb = ET.fromstring(z.read("xl/workbook.xml"))
rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
rel_map = {r.get("Id"): r.get("Target") for r in rels}


def col_idx(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


for i, sh in enumerate(wb.find("m:sheets", NS)):
    name = sh.get("name")
    target = rel_map[sh.get("{%s}id" % NS["r"])].lstrip("/")
    path = target if target.startswith("xl/") else "xl/" + target
    root = ET.fromstring(z.read(path))
    rows = []
    for row in root.iter("{%s}row" % NS["m"]):
        vals = {}
        for c in row.findall("m:c", NS):
            t = c.get("t")
            v = c.find("m:v", NS)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
            else:
                val = v.text if v is not None else ""
            vals[col_idx(c.get("r"))] = val
        if vals:
            rows.append([vals.get(k, "") for k in range(max(vals) + 1)])
    fn = os.path.join(out_dir, f"{i}_{re.sub(r'[^0-9A-Za-z一-鿿]+', '_', name)}.csv")
    with open(fn, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    print(f"sheet[{i}] {name}: {len(rows)} 行 → {fn}")
