# 一进二打板 · 数据采集与分析操作手册（RUNBOOK · 本地通道版）

> 目标：每天盘后采集首板特征 → 攒够一周 → 回测出「特征 + T+1/T+2/T+3 真实持仓收益」主表 → 据此重估评分与止损。
> 字段口径见 [DATA-SCHEMA.md](./DATA-SCHEMA.md)，评分规则见 [references/scoring-rules.md](./references/scoring-rules.md)。

## 0. 一次性准备

- 本机通达信终端（TQ 版）已启动；tqcenter 位于 `D:\new_tdx_mock\PYPlugins\sys`（脚本已内置该路径）。
- Python 3.13（`py -3.13`），依赖 pandas（tqcenter 自带调用）。
- 无需 token、无需访问云端服务。
- 可选自检（离线，不联网不连终端）：`py -3.13 scripts/test_scoring.py` → 应 **44/44 全过**。

---

## 1. 每个交易日 · 盘后建池（必做，约 15:00 后）

```powershell
cd D:\CC-WORKSPACE\tdx-local\.claude\skills\daban-yijinerb
py -3.13 scripts\run_modeA.py
```

产出（当前目录 + 自动归档 `history/<日期>/`）：
- `modeA-features.csv` —— 当日首板**全量特征**（40 列，分析主料）
- `modeA-pool.json` —— 全量字段（供次日模式B 读取）
- `modeA-result.md` —— 人读监测池表

**要点**：每天都要跑，`history/` 逐日累积，这是回测的原料。跑一次≈几十只首板、1–2 分钟。
数据日取自交易日历（最近交易日）；节假日跑会取到最后一个交易日数据。

---

## 2. 次日 9:25–9:29 · 竞价定夺（可选，想采集竞价特征就做）

```powershell
py -3.13 scripts\run_modeB.py
```

产出：`modeB-features.csv`（高开/委比/竞价分/身位/可成交性/是否首选）+ `modeB-data.json` + `modeB-result.md`。
- 必须在 **9:25–9:29** 窗口内跑，此时快照 Now=竞价撮合价才有效；非窗口会得到连续竞价/昨收口径。
- 本地通道量比缺失 → 竞价评分满分 70，池内统一缺失不影响排序。

---

## 3. 攒够 ≥5 个交易日后 · 回测出分析主表

```powershell
py -3.13 scripts\backtest.py
```

产出（当前目录）：
- **`backtest-samples.csv`** ← **分析主表**：每只首板的全部特征 + `T+1/T+2/T+3` 三日走势 + 真实持仓收益
- `backtest-report.md` ← 人读统计（各特征分档成功率 + **T+1 制度下真实持仓收益**段）
- `backtest-samples.json`

**看什么**：
- 「T+1 制度下真实持仓收益」段的 `次日开盘卖(=隔夜跳空)` 一行 → 用其 `≤-3% / ≤-5% 占比、中位` **定 T+2 止损阈值**。
- 各特征分档的连板率是否单调拉开 → 判断评分档位是否还有区分度。
- 最近 1–2 天的样本 `t2_pending=true`（T+2 还没发生）会自动跳过持仓统计，属正常。

---

## 4. 交给我做重估（每周一次）

把 **`backtest-samples.csv`** 发我即可。我会做：
1. **可成交性分层**：买得到（高开 4.5–7）vs 顶一字买不进，分别的成功率与收益。
2. **T+2 止损阈值**：用隔夜跳空分布定 `-3% / -5%` 到底该取哪档。
3. **验证 3.2.4 评分调整**：卡位/封成比/零开板/封流比 改动后区分度是否变好。
4. **新因子检验**：自算的 封成比/委比/换手/市值 有没有预测力。
→ 据结论再出一版评分/止损补丁。

---

## 5. 常见问题

| 现象 | 说明 / 处理 |
|---|---|
| `未取得涨停清单` / 返回空 | 终端没启动，或盘后数据尚未更新——先确认 TQ 终端在跑，稍后重跑。 |
| ZDT 明细字段全 0 | 数据日缓存被清（多见于长假后首个盘后前）——当日盘后再跑即可。 |
| 回测样本少 / 很多 `t2_pending` | 数据日不够或临近今天，多攒几日再跑。 |
| `UnicodeEncodeError` | 脚本已内置 UTF-8 包装；若自行内联 `py -e` 中文报错，用脚本文件。 |
| 换机器 | 修改 `scripts/common.py` 顶部 `TQ_PATH` 指向新终端的 `PYPlugins\sys`；`history/` 数据留本地不受影响。 |

---

## 6. 命令速查

```powershell
# 盘后（每日）
py -3.13 scripts\run_modeA.py
# 竞价窗口 9:25–9:29（可选）
py -3.13 scripts\run_modeB.py
# 一周后回测
py -3.13 scripts\backtest.py
# 离线自检（不联网）
py -3.13 scripts\test_scoring.py
```

> 与云端原版（mjs + token）完全兼容：输出文件名/列名一致，`history/` 可跨通道拼接；原目录 `D:\CC-WORKSPACE\TDX-LOCAL\tdx-daban-yijinerb-PS-SKILL` 保留未动。
