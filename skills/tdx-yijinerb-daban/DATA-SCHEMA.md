# 一进二打板 · 数据记录 Schema（v3.3 本地通道）

本技能把**每一步采集到的原始 + 派生字段尽量完整落盘**，供后续数据分析与策略调整。所有产物均 UTF-8（CSV 含 BOM）、列序稳定、可跨日拼接，**与云端原版（v3.2.5）完全兼容**。

## 落盘产物一览

| 文件 | 由谁产出 | 内容 | 归档 |
|---|---|---|---|
| `modeA-pool.json` | `scripts/run_modeA.py` | 当日首板池**全量字段**（meta + 每只 full record，含行情快照与评分明细 notes） | `history/<日期>/` |
| `modeA-features.csv` | `scripts/run_modeA.py` | 首板池**扁平特征表**（FEATURE_COLS，40 列，见下） | `history/<日期>/` |
| `modeB-data.json` | `scripts/run_modeB.py` | 次日竞价快照 + 打分/选择（JSON） | `history/<日期>/` |
| `modeB-features.csv` | `scripts/run_modeB.py` | 竞价**扁平特征表**（BID_COLS，22 列） | `history/<日期>/` |
| `backtest-samples.csv` | `scripts/backtest.py` | **首板特征 + T+1/T+2/T+3 三日窗口结果**（分析主表） | 当前目录 |
| `backtest-samples.json` | `scripts/backtest.py` | 同上，JSON | 当前目录 |

> 分析主表是 **`backtest-samples.csv`**：它把 `modeA-features` 的全部特征与「买入日 T+1 / 卖出日 T+2 / T+3」的真实走势和持仓收益 join 在一起（`backtest.py` 从 `history/*/modeA-pool.json` 读特征、用本地日K回补三日结果）。

## 数据来源对照（本地通道）

| 原字段 | 本地来源 | 口径说明 |
|---|---|---|
| 涨停池 | B007 选股公式（全A）→ 日K验证首板 | 当日 ≥9.8% 且前两日均 <9.8% |
| `firstTime` / `lastTime` / `openCnt` | `get_zdt_data`：FirstTimeZT / LastTimeZT / OpenTimesZT | 归一化为 HH:MM:SS；0/空 → None |
| `fdje`（封单金额） | FDVolMaxZT（最大封单**量**，手）× 100 × 涨停价 | 换算值；若接口单位调整需校准 |
| `fdje` 补位（v3.3.1） | ZDT 全零时（节假日/盘后未更新）：收盘快照买一量×100×涨停价（买一=涨停价且卖一空才算封住，否则 0） | `fdjeSource`：`zdt-max` / `close-bid1` / `close-unsealed`；补位口径=收盘封单，**小于盘中最大封单** |
| `maxFdje` | 同 fdje（本地单一封单口径） | |
| `boardType` | `deduce_board_type` 反推（K线 open vs ztPrice + 开板次数） | 与原版逻辑一致 |
| `lianban` | 日K收盘序列连续 ≥9.8% 天数 | |
| `ztAmount` | 日K当日成交额（元；接口原始为万元，`fetch_klines` 已 ×1e4） | v3.3.1 前误存为万元 |
| `fcb` 封成比 | **自算** fdje ÷ ztAmount × 100（百分数） | 对齐原接口口径（002167 一字板=91.6），≥8 达标；v3.3.1 前因单位错位偏大约 100 倍 |
| `openCnt` | ZDT 全零（首封时间也缺）时置 None，不当作"零开板" | |
| `theme` / `reason` | `get_relation` 概念板块（前5个，"."拼接） | **近似源**，`themeSource=concept-approx`；reason 恒空 |
| `floatCap` / `ltgb` / `zsz` | `get_stock_info`：ActiveCapital / J_zgb × 现价 | |
| `ztPrice` / `dtPrice` | 昨收 ×1.1 / ×0.9（主板） | |
| `wtb` 委比 | 五档买卖量自算 (B-S)/(B+S)×100 | |
| `lb` 量比 | **本地快照无此字段 → None** | 竞价评分该项跳过（满分70） |
| `hsl` 换手 | 成交量 ÷ 流通股本 自算 | |
| 快照 OHLC/量额/内外盘/均价 | `get_market_snapshot` | Volume=手，Amount 已转元 |

## 一、`modeA-features.csv`（首板日特征，FEATURE_COLS）

| 列 | 含义 |
|---|---|
| `dataDate` | 首板数据日 `YYYYMMDD`（=T日） |
| `code` / `name` / `setcode` | 代码 / 名称 / 市场(0深1沪) |
| `chg` | 首板日涨幅% |
| `todayChg` | 由日K算的首板日涨幅%（校验用） |
| `firstTime` / `lastTime` | 首次 / 最近涨停时间（ZDT 接口） |
| `openCnt` | 涨停打开(炸板)次数 |
| `lianban` | 连续涨停天数（首板=1，日K计算） |
| `boardType` | 板型（一字/换手/T字…，反推补全） |
| `theme` | 概念板块近似（`.`拼接）；`reason` 恒空 |
| `fdje` / `maxFdje` | 封单金额(元，由封单量换算) |
| `ztAmount` | 涨停当日成交额(元) |
| `fengLiu` | **封流比 = fdje ÷ 流通市值**（封板硬度主指标，小数） |
| `floatCap` | 流通市值(元)：ActiveCapital×现价 |
| `fcb` | 封成比（自算 fdje/ztAmount） |
| `qualityScore` | 封板质量分（0-100，见 `references/scoring-rules.md`） |
| `tradable` | 可成交性判定（一字·买不进 / 留打板空间·可参与） |
| `qNow` `close` `open` `high` `low` | 现价 / 昨收 / 今开 / 最高 / 最低 |
| `volume` / `amount` | 成交量(手) / 成交额(元) |
| `lb` | 量比（本地通道恒 None） |
| `hsl` | 换手率%（自算） |
| `average` | 均价 |
| `inside` / `outside` | 内盘 / 外盘（主动卖/买量，手） |
| `wtb` | 委比%（五档自算） |
| `nowVol` | 现量 |
| `ztPrice` / `dtPrice` | 涨停价 / 跌停价（昨收±10% 自算） |
| `zsz` | 总市值(元) |
| `ltgb` | 流通股本(万股) |
| `cazaf` | 涨幅%（自算） |

## 二、`modeB-features.csv`（次日竞价特征，BID_COLS）

次日 9:25-9:29 对监测池每只记录（快照 Now=竞价撮合价、Volume=竞价量）。用于**可成交性分层**与竞价因子分析。

| 列 | 含义 |
|---|---|
| `bidDay` | 竞价日 `YYYYMMDD`（=T+1，买入日） |
| `poolDate` | 对应首板日 |
| `regime` / `ztCount` | 竞价日市场环境 / 涨停家数（B007） |
| `code` `name` `setcode` | 标的 |
| `kaiPct` | 竞价高开%（**可成交性核心**：4.5-7 黄金、≥9.5 顶一字买不进） |
| `lb` / `wtb` | 量比（恒 None）/ 委比（五档自算） |
| `ztPrice` `now` `close` | 涨停价(自算) / 竞价撮合价 / 昨收 |
| `qualityScore` | 首板质量分（来自模式A） |
| `auction` `base` `posBonus` `final` | 竞价分 / 基础分 / 身位加分 / 综合分 |
| `hotTheme` `position` | 题材(概念近似) / 身位（龙头/卡位/跟风/独票） |
| `tradable` | 可成交性 |
| `selected` | 是否系统首选 |

## 三、`backtest-samples.csv`（分析主表 = 特征 + 三日结果）

列 = `day` + 全部 FEATURE_COLS（除 dataDate）+ 三日窗口结果（OUTCOME_COLS）：

| 结果列 | 含义 |
|---|---|
| `t1_open/high/low/close` | **买入日 T+1** OHLC |
| `t1_chg` `t1_sealed` | T+1 涨幅% / 是否封二板 |
| `entry` | 打板成本近似（=T+1 收盘） |
| `t2_open/high/low/close` | **卖出日 T+2** OHLC（T+1 制度下最早可卖日） |
| `t2_gap` | 隔夜跳空% = **T+1买→T+2开盘卖**收益 |
| `t2_close_ret` | T+1买→T+2收盘卖 收益% |
| `t2_pending` | T+2 是否尚未发生 |
| `t3_close` `t3_ret_fromT2` | T+3 收盘 / 相对 T+2 收益% |
| `sealed` `touched` `nextHigh` | （=T+1 口径）一进二成功 / 触板 / 次日最高涨幅% |

> **一进二成功** = T+1 收盘涨幅 ≥ 9.8%；**真实持仓收益**看 `t2_gap`/`t2_close_ret`（T+1 制度：买入日不可卖，最早 T+2 卖）。

---

## 采集流程（攒数据）

```powershell
# 每个交易日盘后各跑一次（累积 history/）：
py -3.13 scripts\run_modeA.py
# 次日 9:25-9:29 竞价窗口（可选，用于竞价特征）：
py -3.13 scripts\run_modeB.py
# 攒够若干日后回测（join 三日结果 → 分析主表）：
py -3.13 scripts\backtest.py
```

字段口径若有调整，**以本文件为准**并同步更新 `FEATURE_COLS`/`BID_COLS`（scoring.py）、`csvCols`（backtest.py）。
