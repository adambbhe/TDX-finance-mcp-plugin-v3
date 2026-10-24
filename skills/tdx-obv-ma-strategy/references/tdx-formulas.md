# 可选：把策略装进通达信公式管理器

**这一步不是必须的。** `scripts/obv_ma_scan.py` 已经能完成全部三种模式，且已实测。
装公式的收益只有两个：

1. 在客户端 K 线图上直接看到评分曲线和信号，眼睛能确认脚本算的对不对。
2. MCP 路线从"每票搬 60 个 OBV 值"变成"每票搬 1 个分数"——
   `tdx_formula_process_mul_zb(formula_name="OBVMA", return_count=1)` 一次调用就能给几千只票打分，
   上下文成本降两个数量级。脚本不可用时这是最好的兜底。

> ⚠️ **下面两段公式源码未经实测。** MCP 没有创建公式的接口，我无法在这个环境里编译验证它们，
> 只能保证逻辑与 `score_one()` 一一对应、语法按通达信规范书写。
> 粘贴后请在公式管理器里点「测试公式」确认通过，并挑 1~2 只票和脚本结果对一下分数。

## 安装步骤

通达信 → 功能 → 公式系统 → 公式管理器 → 选「技术指标」或「条件选股」→ 新建 →
填公式名（`OBVMA` / `OBVMAXG`）→ 粘贴源码 → 测试公式 → 确定。

参数全部写死在源码里，**参数区留空**，这样 MCP 调用时 `formula_arg` 也留空，不会对不上。

## 一、技术指标 `OBVMA`（出评分，可排序）

```
{OBV+MA 量价共振评分 —— 输出 SCORE 0~100}
M1:=5; M2:=10; M3:=20; M4:=60; MM:=30;

VA:=IF(C>REF(C,1),V,IF(C<REF(C,1),-V,0));
OB:=SUM(VA,0);
OBM:=MA(OB,MM);
A1:=MA(C,M1); A2:=MA(C,M2); A3:=MA(C,M3); A4:=MA(C,M4);

{价格维 0~50}
P:=IF(A1>A2,5,0)+IF(A2>A3,5,0)+IF(A3>A4,5,0)+IF(C>A1,5,0)
   +IF(C>A3,10,0)+IF(A3>REF(A3,5),10,0);
BS:=C/A3-1;
P0:=IF(BS>=0 AND BS<=0.08,10,IF(BS>0.15,0,IF(BS<0,4,6)));
PRICE:P+P0,COLORRED;

{量能维 0~50}
Q:=IF(OB>OBM,18,0)+IF(OB>REF(OB,5),12,0)+IF(OB>REF(OB,10),8,0);
HH:=HHV(OB,60); LL:=LLV(OB,60);
POS:=IF(HH>LL,(OB-LL)/(HH-LL)*100,50);
Q0:=IF(POS>=80,12,IF(POS>=50,7,IF(POS>=30,3,0)));
TOPD:=C>=HHV(C,20)*0.995 AND OB<HHV(OB,20);
BOTD:=C<=LLV(C,20)*1.005 AND OB>LLV(OB,20);

{量能退潮：OBV 距 20 日峰值回撤了几天的平均量，仅价格近高位时惩罚}
AV:=MA(V,20);
DD:=IF(AV>0,(HHV(OB,20)-OB)/AV,0);
NEARH:=C>=HHV(C,20)*0.90;
DDPEN:=IF(NEARH AND DD>3 AND NOT(BOTD),IF(DD<=4,-5,IF(DD<=5,-10,-15)),0);

PEN:=MAX(IF(TOPD,-15,0)+DDPEN,-20);
VOLS:MIN(MAX(Q+Q0+PEN+IF(BOTD,8,0),0),50),COLORBLUE;
OBVDD:DD,COLORGRAY;

{总分与标记}
SCORE:MIN(PRICE+VOLS,100),COLORYELLOW,LINETHICK2;
OBVPOS:POS,COLORGRAY;
DRAWICON(TOPD,SCORE+4,2);
DRAWICON(BOTD,SCORE-4,1);
```

输出线顺序：`PRICE` `VOLS` `OBVDD` `SCORE` `OBVPOS`。MCP 调用：

```
tdx_formula_process_mul_zb(formula_name="OBVMA", formula_arg="",
    stock_list=[...], return_count=1, count=250, dividend_type=1, xsflag=1)
```

## 二、条件选股 `OBVMAXG`（出选中/未选中）

对应"双多共振且排除顶背离"这一档，即脚本的 `--quadrant 双多共振 --no-topdiv` 再加严一点
（额外要求 OBV 创 20 日新高）。

```
{OBV+MA 双多共振选股}
M1:=5; M2:=10; M3:=20; M4:=60; MM:=30;

VA:=IF(C>REF(C,1),V,IF(C<REF(C,1),-V,0));
OB:=SUM(VA,0);
OBM:=MA(OB,MM);
A1:=MA(C,M1); A2:=MA(C,M2); A3:=MA(C,M3); A4:=MA(C,M4);

TREND:=A1>A2 AND A2>A3 AND A3>A4;      {均线完全多头排列}
ABOVE:=C>A3;                            {站上 MA20}
SLOPE:=A3>REF(A3,5);                    {MA20 上行}
BIASOK:=C/A3-1<0.15;                    {不追高}
VUP:=OB>OBM;                            {OBV 在 30 日均线上方}
VSLOPE:=OB>REF(OB,5);                   {资金 5 日净流入}
VNH:=OB>=HHV(OB,20);                    {OBV 创 20 日新高}
TOPD:=C>=HHV(C,20)*0.995 AND OB<HHV(OB,20);
BOTD:=C<=LLV(C,20)*1.005 AND OB>LLV(OB,20);

AV:=MA(V,20);                           {量能退潮过滤}
DD:=IF(AV>0,(HHV(OB,20)-OB)/AV,0);
NEARH:=C>=HHV(C,20)*0.90;
DDBAD:=NEARH AND DD>3 AND NOT(BOTD);

TREND AND ABOVE AND SLOPE AND BIASOK AND VUP AND VSLOPE AND VNH
  AND NOT(TOPD) AND NOT(DDBAD);
```

MCP 调用：

```
tdx_formula_process_mul_xg(formula_name="OBVMAXG", formula_arg="",
    stock_list=[...], return_count=1, count=250, dividend_type=1)
```

## 与脚本的对应关系

| 脚本字段 | 公式变量 |
|---|---|
| `price_score` | `PRICE` |
| `vol_score` | `VOLS` |
| `score` | `SCORE` |
| `obv_pos_pct` | `OBVPOS` / `POS` |
| `top_div` / `bot_div` | `TOPD` / `BOTD` |
| `obv_dd_days` | `OBVDD` / `DD` |
| `dd_penalty` | `DDPEN` |

**改了一边就要改另一边**，否则客户端看到的分数和脚本给的不一样。基准始终是
`references/scoring.md` 的分数表。

## 注意

- `SUM(VA,0)` 是从数据窗口第一根 K 线开始的累加，所以客户端里显示的 OBV 绝对值取决于你加载了
  多少根 K 线——和脚本的 `--count 250` 对齐才能比对。OBV 只看相对关系，见 SKILL.md 硬约束。
- **量纲**：通达信公式里的 `V` 对 A 股是「手」，所以内联的 `OB:=SUM(VA,0)` 和内置 `OBV` 公式
  同量纲，数值可直接对照（已实测：600674 单日 OBV 变动 −279,609.5 手 = 当日成交
  27,960,956 股 ÷ 100）。退潮项 `DD` 是 `OB/AV` 两个手量相除，不需要换算；
  脚本那边 `get_market_data` 的 Volume 是「股」，所以代码里先 `/100`——算法一致，只是单位入口不同。
- `DRAWICON` 只在客户端画图时有意义，走 MCP 批量接口时会被忽略，不影响数值输出。
