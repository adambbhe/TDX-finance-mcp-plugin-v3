# TDX Finance MCP Plugin v3 — 测试报告

- 生成时间: 2026-10-24T07:42:49.307Z
- 测试标的: 000001  | Token: TDX-971f51…
- 工具: 6/6 可用 | F10: 26/32 可用 | 技能: ✅43 🟡2 ❌0

## 1. 核心工具

| 工具 | 状态 | 错误码/说明 | 耗时 |
|---|---|---|---|
| tdx_quotes | ✅ |  | 153ms |
| tdx_kline | ✅ |  | 109ms |
| tdx_lookup_stock | ✅ |  | 193ms |
| tdx_screener | ✅ |  | 283ms |
| tdx_indicator_select | ✅ |  | 1480ms |
| tdx_api_data | ✅ |  | 100ms |

## 2. F10 探测矩阵（规范配对）

| entry\|fixedTag | 状态 | 说明 | 耗时 |
|---|---|---|---|
| tdxf10_gg_comreq|jglhb | ✅ | 接口可达但空数据(0行) | 110ms |
| tdxf10_gg_fhrz_fh|fh | ❌ ERR | 未注册(E|-7202) | 91ms |
| tdxf10_gg_fhrz|fhlszs_gxl | ✅ |  | 294ms |
| tdxf10_gg_fhrz|fhpm_pxrzb | ✅ |  | 108ms |
| tdxf10_gg_fhrz|pxmz | ✅ |  | 86ms |
| tdxf10_gg_gbjg|gbjg | ✅ |  | 137ms |
| tdxf10_gg_gbjg|xslt | ✅ |  | 103ms |
| tdxf10_gg_gdyjcgmx|gdjc | ❌ ERR | 业务错误(ErrorCode=-1005) | 125ms |
| tdxf10_gg_gdyjcgmx|gdjcmxrq | ❌ ERR | 业务错误(ErrorCode=-1005) | 186ms |
| tdxf10_gg_gdyj|cgbd | ✅ |  | 96ms |
| tdxf10_gg_gdyj|gdrs | ✅ |  | 120ms |
| tdxf10_gg_gdyj|jgcg | ✅ |  | 138ms |
| tdxf10_gg_gdyj|jgcgqk | ✅ |  | 116ms |
| tdxf10_gg_gdyj|ltgd | ✅ |  | 183ms |
| tdxf10_gg_gsgk|0 | ✅ |  | 105ms |
| tdxf10_gg_gsgk|20 | ✅ |  | 124ms |
| tdxf10_gg_gsgk|4 | ✅ |  | 104ms |
| tdxf10_gg_gsgk|5 | ✅ |  | 110ms |
| tdxf10_gg_iyds|yxsbxx | ❌ ERR | 未注册(E|-7202) | 80ms |
| tdxf10_gg_jyds|dzjy | ✅ |  | 111ms |
| tdxf10_gg_jyds|rzrq | ✅ |  | 99ms |
| tdxf10_gg_jyds|zjlx | ✅ |  | 125ms |
| tdxf10_gg_jyds|ztfx | ✅ | 接口可达但空数据(0行) | 104ms |
| tdxf10_gg_rdtc|sjcd | ✅ |  | 215ms |
| tdxf10_gg_rdtc|zttzbkz | ✅ |  | 103ms |
| tdxf10_gg_rdtc|zttzztk | ✅ |  | 98ms |
| tdxf10_gg_sj|fh_sj | ❌ ERR | 业务错误(ErrorCode=-1005) | 144ms |
| tdxf10_gg_sj|qhgp | ❌ ERR | 业务错误(ErrorCode=-1005) | 97ms |
| tdxf10_gg_ybpj|yjyg | ✅ |  | 96ms |
| tdxf10_gg_ybpj|yzyq | ✅ |  | 130ms |
| tdxf10_gg_zlcc|bszj | ✅ |  | 121ms |
| tdxf10_gg_zxts|gsgy | ✅ |  | 101ms |

## 3. 技能可用性

| 技能 | 结论 | 依赖工具 | 依赖F10 entry |
|---|---|---|---|
| tdx-agzxsb | ✅可用 | tdx_quotes, tdx_screener |  |
| tdx-bkbj | ✅可用 | tdx_api_data, tdx_kline | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-board-cpbd | ✅可用 | tdx_api_data |  |
| tdx-board-valuation | ✅可用 | tdx_api_data |  |
| tdx-bxzjxw | ✅可用 | tdx_api_data | tdxf10_gg_zlcc |
| tdx-chltz | ✅可用 | tdx_api_data | tdxf10_gg_jyfx |
| tdx-company-info | ✅可用 | tdx_api_data | tdxf10_gg_zxts, tdxf10_gg_gsgk |
| tdx-czzdxfxjs | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_indicator_select | tdxf10_gg_rdtc |
| tdx-dividend-financing | 🟡部分 | tdx_api_data | tdxf10_gg_fhrz, tdxf10_gg_fhrz_fh, tdxf10_gg_sj, tdxf10_gg_gdyjcgmx |
| tdx-dragon-tiger | ✅可用 | tdx_api_data | tdxf10_gg_comreq, tdxf10_gg_jyds |
| tdx-earnings-warning | ✅可用 | tdx_api_data |  |
| tdx-event-driven-short-term-catalyst | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_screener | tdxf10_gg_rdtc |
| tdx-fhgdhb | ✅可用 | tdx_api_data |  |
| tdx-financials | ✅可用 | tdx_api_data | tdxf10_gg_gsgk |
| tdx-fsxypmsb | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-ggtzljyj | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline | tdxf10_gg_ybpj |
| tdx-ggwdzk | ✅可用 | tdx_api_data, tdx_quotes, tdx_screener | tdxf10_gg_zxts, tdxf10_gg_jyds |
| tdx-ggycbfx | ✅可用 | tdx_api_data | tdxf10_gg_ybpj |
| tdx-gszddf | ✅可用 | tdx_api_data |  |
| tdx-hot-topic | ✅可用 | tdx_api_data | tdxf10_gg_rdtc |
| tdx-industry-chain | ✅可用 | tdx_api_data |  |
| tdx-industry-chain-mapping | ✅可用 | tdx_api_data, tdx_quotes, tdx_indicator_select |  |
| tdx-intraday-tracking | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_lookup_stock | tdxf10_gg_jyds |
| tdx-jgccgdfx | ✅可用 | tdx_api_data, tdx_quotes, tdx_indicator_select | tdxf10_gg_rdtc, tdxf10_gg_ybpj, tdxf10_gg_comreq, tdxf10_gg_gdyj |
| tdx-jjzcyjd | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline | tdxf10_gg_ybpj, tdxf10_gg_rdtc |
| tdx-lhbxwfg | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_lookup_stock, tdx_screener, tdx_indicator_select | tdxf10_gg_rdtc, tdxf10_gg_ybpj, tdxf10_gg_comreq, tdxf10_gg_jyds |
| tdx-main-position | ✅可用 | tdx_api_data | tdxf10_gg_comreq, tdxf10_gg_gdyj, tdxf10_gg_gdyj_jgcgmx, tdxf10_gg_zlcc |
| tdx-mrtyjb | ✅可用 | tdx_api_data, tdx_quotes | tdxf10_gg_ybpj, tdxf10_gg_rdtc |
| tdx-obv-ma-strategy | 未知(无可测依赖) |  |  |
| tdx-position-decision | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_screener |  |
| tdx-quant | 未知(无可测依赖) |  |  |
| tdx-report-rating | ✅可用 | tdx_api_data | tdxf10_gg_ybpj |
| tdx-share-capital | ✅可用 | tdx_api_data | tdxf10_gg_gbjg |
| tdx-shareholder-research | ✅可用 | tdx_api_data | tdxf10_gg_gdyj |
| tdx-stock-events | ✅可用 | tdx_api_data | tdxf10_gg_gdyj, tdxf10_gg_jyds, tdxf10_gg_gdyj_jgcgmx |
| tdx-tczqcxx | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_lookup_stock, tdx_screener | tdxf10_gg_rdtc, tdxf10_gg_ybpj, tdxf10_gg_jyds |
| tdx-trade-plan | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_indicator_select | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-trading-info | 🟡部分 | tdx_api_data | tdxf10_gg_iyds, tdxf10_gg_jyds |
| tdx-valuation-pricing-framework | ✅可用 | tdx_api_data, tdx_quotes, tdx_indicator_select | tdxf10_gg_ybpj |
| tdx-wxd-a | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_screener | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-wxd-bk | ✅可用 | tdx_api_data, tdx_quotes, tdx_screener | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-wxd-etf | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_screener | tdxf10_gg_rdtc |
| tdx-wxd-jj | ✅可用 | tdx_api_data, tdx_quotes, tdx_screener | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-yijinerb-daban | 未知(无可测依赖) |  |  |
| tdx-yjygby | ✅可用 | tdx_api_data | tdxf10_gg_ybpj |
| tdx-zjftjytl | ✅可用 | tdx_api_data | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
| tdx-ztltby | ✅可用 | tdx_api_data, tdx_quotes, tdx_kline, tdx_lookup_stock, tdx_screener | tdxf10_gg_rdtc, tdxf10_gg_ybpj, tdxf10_gg_jyds, tdxf10_gg_comreq |
| tdx-zzjdysyfx | ✅可用 | tdx_api_data, tdx_quotes, tdx_lookup_stock | tdxf10_gg_rdtc, tdxf10_gg_ybpj |
