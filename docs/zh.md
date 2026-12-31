# CopperLoop · 用 KiCad 独立验证 PCB Agent 的操作结果

[English](../README.md) · [评测协议](evaluation/v1/CONTRACT.md) · [四模型 H2 实测](evaluation/v1/H2.md) · [版本历史](../CHANGELOG.md)

## v1.0.0 · 同一块板，四种几何输入

H2 原走线符合 KiCad 设计规则，背面的参考铜皮却有 0.48 mm 缺口，工单只允许 0.10 mm。旧地图还把起始焊盘的一段合法出线误标为障碍。新地图保留了这条出路，A* 在相同走线长度下找到三拐点、零缺口的方案。短折线路径搜索在两种地图上都没有通过。

| 本地方法 | 通过场次 | H2 新版全图结果 |
| --- | ---: | --- |
| 朴素走线 | 4/12 | 违反设计规则 |
| 短折线搜索 | 8/12 | 缺口 0.48 mm |
| A* 网格搜索 | 11/12 | 缺口 0 mm |

三块开发板各测了旧版全图、新版全图、MCP 全图和 MCP 按需查询。36 次对照产生 7 条不同路线。H2 的缺口由实验人为引入，结果仅描述这些任务的二维参考面覆盖。

### 四模型 H2 实测

四个模型均通过预检。计划 48 场独立 Agent 试验，实际完成 13 场。GLM 在新版全图下通过一次，MiniMax 在新版全图、MCP 全图、MCP 按需查询下各通过一次。共得到 3 条不同的零缺口走线。其余 9 场因单次响应触及 20,000 Token 上限而没有提交。熔断后 35 场未运行，不能据此给模型排名。

进入按需查询组的三个模型都先请求了全图。确定性方法在 H2 减少了 27.6% 的几何字符，模型没有复现这种节省。[完整数据与顺序效应](evaluation/v1/H2.md)

### 打开交互报告

安装 Python 3.11 及以上版本和 uv 后，在仓库根目录执行以下命令。离线复核使用归档的测量值，不需要 KiCad 和模型密钥。

```sh
uv sync --locked
uv run copperloop eval check docs/evaluation/v1/controls.json
uv run copperloop eval report docs/evaluation/v1/controls.json --out runs/paired.html
uv run copperloop eval report docs/evaluation/v1/h2.json --out runs/h2.html
```

打开 HTML，点击上方四张输入卡片切换同一方法的试验。青色虚线显示实际查询区域。点击工具调用可以查看参数与返回值。只对两组都执行过的同一轮计算输赢。

[![局部查图、工具调用和 H2 零缺口路线](evaluation/v1/dashboard.png)](evaluation/v1/README.md)

### 用 KiCad 独立复验

准备 KiCad CLI 10.0.8。首次下载工程后，可以断网重建板卡并复验所有不同的提交。

```sh
uv run copperloop eval fetch
uv run copperloop eval replay docs/evaluation/v1/h2.json --out runs/h2-replay.html
uv run copperloop eval run --profile paired --out runs/new-study
```

新实验显式使用 `--profile paired`。不指定 profile 时保持历史行为。运行付费模型另需显式开启 `--live` 并通过预检。详见[稳定版接口约定](evaluation/v1/CONTRACT.md)。

## 早期布铜示例

在一块双层 PCB 上，用户要求铺设 GND 铜区，覆盖率至少 90%，并保留原有走线。
DeepSeek 首先选择正面。KiCad 设计规则检查（DRC）通过，但实际覆盖率只有 **81.67%**。
评分器把这项失败和测量值返回给模型。模型随后选择背面，在一份新副本上达到 **96.48%**。

[English](../README.md) · [开放式规划](planning/README.md) · [真实工程评测](real/README.md) · [v0.3 评测集](#v03-评测集) · [完整工具调用记录](example-trace.json) · [逐轮评分与用量](example-result.json)

![原板、首次未达标的正面布铜和通过五项检查的背面布铜](report.png)

## v0.9.3 · 几何输入与评分器审计

H2 的相邻障碍物扩张后刚好相接，旧地图把 0.7375 mm 合法出线标成了障碍。新版按独立多边形内部判断侵入，保留边界接触。即使走线偏移完全发生在焊盘内，向左右各偏 0.10 mm 的两个反例仍会触发 DRC。

17 条有地图标签的路径中，误报从 5 条降到 0 条。19 条评分样例有 7 条应通过、12 条应拒绝，验收结果和失败原因均符合预期。12 次本地对照结果不变，H2 求解器仍有 0.48 mm 参考面缺口。本轮未调用付费模型。新版三块板均按开发集统计。

使用 `eval run --profile open` 运行新版对照。导出及 Harbor 默认使用新版，可加 `--legacy-map` 复现原输入。[审计说明](evaluation/v093/README.md) · [样例集](../src/copperloop/evaluation/grader_cases.json) · [原板复核记录](evaluation/v093/audit.json)

## v0.9.2 · 四模型回流路径评测

单次响应的输出上限从 6,000 提到 20,000 Token。四个模型均通过 E14 双工具预检，正式评测按模型独立熔断。144 次计划会话中实际执行 36 次，26 次通过，10 次在 H2 耗尽输出额度且未返回动作。其余 108 次未执行，没有足够的三轮数据给模型排名。

H2 的确定性求解器通过 DRC，但参考面缺口仍有 0.48 mm，超过 0.10 mm 上限。MiniMax 在自主查图和结合求解器建议的两次试验中提交了同一条四折弯走线，KiCad 复验测得缺口为 0 mm。该指标只衡量二维几何覆盖。

[评测明细与用量](evaluation/v092/README.md) · [归档数据](evaluation/v092/summary.json)

```sh
uv run copperloop eval report docs/evaluation/v092/summary.json --out runs/20k-report.html
```

## v0.8.1 · 回流路径基线校准

用 KiCad 10.0.8 在原来的八道题上重新验证 24 份提交。端点直连、1 mm 网格规划、DeepSeek 归档首答均通过基础 DRC 和连通性检查。计入参考面要求后，三组各通过 1、8、8 题。网格规划只使用公开几何。R08 的模型走线比网格方案长 0.828 mm，多两个折弯，最小余量多 0.207 mm。已知题的通过率不能说明真实板卡上的泛化能力。

评分门槛保持不变。新版统计把任务未通过分为预算耗尽和异常停止。无法测量的自交路径计为拓扑失败，只有实际测到的缺口计入缺少参考面。离线复核使用已记录的 DRC 结果，无需 KiCad 或模型凭据。

```sh
uv run copperloop return-path calibrate docs/return-path/summary.json
uv run copperloop return-path calibrate docs/return-path/summary.json --check docs/return-path/calibration/result.json
```

[设计与复现说明](return-path/calibration/README.md)

## v0.8.0 · 回流路径完整性

16 条等长对照走线全部通过 KiCad DRC 和连通性检查。其中 7 条跨过参考面缺口，
1 条距离铜边只有 0.25 mm，最终 8 条满足本组测试要求。

![交错开窗板的走线与参考面投影](return-path/report.png)

评分器从重新铺铜后的 PCB 读取 B.Cu 上的 GND 铜区，只保留同时覆盖两端地脚的连通块。
它沿 F.Cu 信号中心线计算缺口的起止位置、总长和最长连续长度，再将参考面向内收缩
0.50 mm 测量两侧余量。该距离是实验阈值。实际回流电流分布、阻抗和 EMI 需要进一步分析。

通过所有基础检查后，按满足余量要求的线长比例给分。只有全程通过才得 100 分。
同名孤岛不计入有效参考铜面。上方与下方两条对照线的长度和折弯数相同。

- **模型实测**　通过 dsh 配置连接 DeepSeek Flash。每题只提供端点、开窗、孤岛和约束，
  模型自主提交中间折点。最多四次提交，本次八题均在第一次通过。每题只跑一轮，
  没有观察到失败后的纠错，也无法据此推断真实板卡的布线成功率。
- **真实 PCB 复核**　按工单去重后，重建了 E14 温控板上的 8 个已通过方案。
  扣除焊盘覆盖段后，/OPTO_A 下方的铺铜缺口从 0.0005 mm 增至 0.9009–1.1277 mm，
  /K7R 仍为 0。该结果用于定位复核区域，保留原有 ECO 评分。

![E14 修改前后的参考铜面](return-path/thermo.png)

```sh
# 离线生成交互报告，无需模型或 KiCad
uv run copperloop return-path report docs/return-path/summary.json

# 以下使用 KiCad 10.x。重放 24 条走线不会重新调用模型
uv run copperloop return-path replay docs/return-path/summary.json
uv run copperloop return-path run
uv run copperloop return-path grade --case R01 --waypoints docs/return-path/example.json

# 也可以在导出的 before.kicad_pcb 副本上只改 CLK 线段，另存为 edited.kicad_pcb
uv run copperloop return-path export --case R01
uv run copperloop return-path grade --case R01 --board edited.kicad_pcb

# 首次获取校验过的上游板卡后，重放真实 ECO 工单
uv run copperloop bench fetch
uv run copperloop return-path transfer docs/eco/transverse/summary.json

# 可选，读取 dsh 凭据并调用模型，会产生 API 用量
uv run copperloop return-path run --case R08 --dsh
```

[实验设计](return-path/README.md) · [冻结配置](return-path/plan.json) · [试验记录](return-path/summary.json) · [真实板卡数据](return-path/transfer.json)

## v0.7.27 · 根据夹具尺寸调整最后一次移动的步数

在四组已测长方形夹具上，两种策略各提交 251 次，通过数从 58/76 增至 76/76。
新增通过的 18 组都来自 R6 夹具变窄的条件，采用同一方案。尚未验证新板上的效果。

```sh
uv run copperloop eco report docs/eco/transverse/summary.json
uv run copperloop eco replay docs/eco/transverse/summary.json
uv run copperloop eco transverse --jobs 3
```

[实验设计](eco/transverse/README.md) · [逐组对照](eco/transverse/report.png) · [统计](eco/transverse/statistics.json)

## v0.7.26 · 只改变长方形夹具的一条边

四组新尺寸中，等距转向让通过数从 45/76 增至 58/76。
R1 夹具增高时多通过 13 组，R6 夹具变窄时仍有 18 组共同失败。
向左移动三格能避开夹具，却触发铜间距冲突。向上避开夹具至少需要四格。

```sh
uv run copperloop eco report docs/eco/aspect/summary.json
uv run copperloop eco replay docs/eco/aspect/summary.json
uv run copperloop eco aspect --jobs 3
```

[实验设计](eco/aspect/README.md) · [逐组对照](eco/aspect/report.png) · [统计](eco/aspect/statistics.json)

## v0.7.25 · 碰撞转移后，用最后一次提交等距转向

同步平移把碰撞转移到另一元件时，最后一次尝试垂直方向的等距移动，前三次提交保持一致。
已测组合从 63/76 提升至 76/76，13 组恢复复用同一方案。
新增组合两种策略均通过 76/76，转向触发 0 次，暂时无法确认迁移收益。

```sh
uv run copperloop eco report docs/eco/redirect/summary.json
uv run copperloop eco replay docs/eco/redirect/summary.json
uv run copperloop eco redirect --jobs 3
```

[实验设计](eco/redirect/README.md) · [逐组对照](eco/redirect/report.png) · [统计](eco/redirect/statistics.json)

## v0.7.24 · 独立改变两个夹具的尺寸

冻结上版策略，在同一块温控板上分别组合 0.4 和 0.8 mm 方形夹具。
双侧规则通过 4/76，连续碰撞恢复通过 63/76。剩余 13 组失败全部集中于 R1 小、R6 大的组合，
反向组合通过 19/19。报告可切换尺寸，保留探测编号，查看为何第三次向左平移后撞上 D2。

```sh
uv run copperloop eco report docs/eco/sizes/summary.json
uv run copperloop eco replay docs/eco/sizes/summary.json
uv run copperloop eco sizes --jobs 3
```

[实验设计](eco/sizes/README.md) · [逐组对照](eco/sizes/report.png) · [统计](eco/sizes/statistics.json)

## v0.7.23 · 单侧碰撞重复出现时，何时允许同步平移

同一元件换位后仍撞上同一邻件，且再次触发同类型、同网络的焊盘间距冲突时，
求解器可以尝试同步平移。五块开发板通过数从 77/95 提高到 95/95，提交从 294 次降至 276 次。
前四块板的提交序列完全一致。新增通过的 18 组都来自 E14，并收敛到同一方案。
E14 已参与规则设计，这组结果只能说明开发集回归表现。

```sh
uv run copperloop eco report docs/eco/persistence/summary.json
uv run copperloop eco replay docs/eco/persistence/summary.json
uv run copperloop eco persistence --jobs 3
```

[实验设计](eco/persistence/README.md) · [逐组对照](eco/persistence/report.png) · [统计](eco/persistence/statistics.json)

## v0.7.22 · 双侧碰撞规则在新板上失效

在未参与双元件 ECO 调参的温控板上，重复碰撞后允许同步平移通过 19/19，要求两个元件同时受阻仅通过 1/19。其余 18 组都只有 R1 撞到固定邻件 U1。112 次提交仅含 7 个不同方案，其中 2 个通过。每轮仍只探测一次、检查六对位置，最多提交四次。

```sh
uv run copperloop eco report docs/eco/thermo/summary.json
uv run copperloop eco replay docs/eco/thermo/summary.json
uv run copperloop eco thermo --jobs 3
```

[实验设计](eco/thermo/README.md) · [逐组对照](eco/thermo/report.png) · [统计](eco/thermo/statistics.json)

## v0.7.21 · 多板并行校验

按板独立校验，再按工单顺序合并。四块板的离线报告在本机从串行中位数 53.02 秒降至四进程 29.17 秒。六次运行的 HTML 和统计文件逐字节相同。并行占用更多 CPU，可用 `--audit-jobs 1` 保持串行。计时不含模型和 KiCad 实测。

[复测脚本](eco/audit/measure.py) · [原始计时](eco/audit/timings.json)

## v0.7.20 · 模型总选 Y，还是总选第二项？

分别控制策略位置和字母标签。只交换位置有 6/18 对改变策略，只换字母有 2/18 对改变。九种决策里，两种始终选第二项，零种始终选同一字母。每种排列只问一次。

```sh
uv run copperloop eco report docs/eco/factorial/summary.json
uv run copperloop eco replay docs/eco/factorial/summary.json
uv run copperloop eco factorial
```

[实验设计](eco/factorial/README.md) · [逐组对照](eco/factorial/report.png) · [统计](eco/factorial/statistics.json)

## v0.7.19 · 同序波动和换序差异

固定输入做三轮对照。同序重复有 2/54 对选择不同，换序有 42/81 对选择不同。四种问题始终选 Y。Y 一直在第二位，暂时无法区分标签和顺序的影响。比较重复使用同一批回答。

```sh
uv run copperloop eco report docs/eco/consistency/summary.json
uv run copperloop eco replay docs/eco/consistency/summary.json
uv run copperloop eco consistency
```

[实验设计](eco/consistency/README.md) · [逐组对照](eco/consistency/report.png) · [统计](eco/consistency/statistics.json)

## v0.7.18 · DeepSeek 匿名选择后续策略

把 40 组出现分歧的起点合并成 9 种输入，交换 X、Y 后有 4 种改变选择。按轨迹回放分别通过 62 和 73 组。分歧回退到双侧规则和单用规则都是 76 组。模型仅负责选策略，后续使用已验证的实测轨迹。

```sh
uv run copperloop eco report docs/eco/referee/summary.json
uv run copperloop eco replay docs/eco/referee/summary.json
uv run copperloop eco referee
```

[实验设计](eco/referee/README.md) · [逐组对照](eco/referee/report.png) · [统计](eco/referee/statistics.json)

## v0.7.17 · 根据双侧碰撞决定是否同步移动

仅在上一次提交时两个元件都撞到固定邻件，才考虑同步平移。旧板找回 15 组，MIDI 保留 19 组，两边总提交次数均为 221。76/76 来自四块开发板上的重复起点，仍需用新项目检验迁移能力。

```sh
uv run copperloop eco report docs/eco/bilateral/summary.json
uv run copperloop eco replay docs/eco/bilateral/summary.json
uv run copperloop eco bilateral --jobs 3
```

[实验设计](eco/bilateral/README.md) · [逐组对照](eco/bilateral/report.png) · [统计](eco/bilateral/statistics.json)

## v0.7.16 · 重复碰撞后同步平移

E13 的 19 组起点全部恢复，前三块板却丢了 15 组，其中 E11 丢了 10 组。总通过数从 57 增到 61，四块板都已参与开发。保留全部失败轨迹，探测、评分和四次提交上限不变。

```sh
uv run copperloop eco report docs/eco/translate/summary.json
uv run copperloop eco replay docs/eco/translate/summary.json
uv run copperloop eco translate --jobs 3
```

[实验设计](eco/translate/README.md) · [逐组对照](eco/translate/report.png) · [统计](eco/translate/statistics.json)

## v0.7.15 · 第四块板暴露布局盲区

首次把双元件 ECO 迁移到 MIDI4MiSTer。两种冻结策略都是 **0/19**，共 152 次提交全部在布局时失败。独立构造的校准板在同一评分器下得到 87.659 分。工单 E13 新增指定通孔连接器端点，所有过孔和背面走线保持不变。

```sh
uv run copperloop eco report docs/eco/holdout/summary.json
uv run copperloop eco replay docs/eco/holdout/summary.json
uv run copperloop eco holdout --jobs 3
```

[实验设计](eco/holdout/README.md) · [逐组对照](eco/holdout/report.png) · [统计](eco/holdout/statistics.json)

## v0.7.14 · 只移动一侧，两条通道都变长

E11 P13 第三次提交只移动了短通道元件，但两路线长分别增加了 0.471 mm 和 0.283 mm。第四次改为联合调整，最终长度差 **1.597 mm**，通过 1.65 mm 限制。三块开发板的离线成绩从 56/57 到 57/57，其他 56 组路径没有变化。此前失败的试验分支也已单独保留。

```sh
uv run copperloop eco report docs/eco/coupling/summary.json
uv run copperloop eco replay docs/eco/coupling/summary.json
uv run copperloop eco coupling --jobs 3
```

[实验设计](eco/coupling/README.md) · [逐组对照](eco/coupling/report.png) · [统计](eco/coupling/statistics.json)

## v0.7.13 · 保留布线顺序，跳出重复的线长结果

连续两次线长相同且仅长度差未通过时，尝试更远的短通道位置。已验证有效的布线先后关系会参与后续决策。三块板的 57 组已知条件从 **52 组通过提高到 56 组**，没有丢失原来的成功。E10 和 E12 均通过 19/19。E11 P13 最终长度差为 1.966 mm，超过 1.65 mm 上限。这是离线求解器实验，未新增模型会话。

```sh
uv run copperloop eco report docs/eco/recall/summary.json
uv run copperloop eco replay docs/eco/recall/summary.json
uv run copperloop eco recall --jobs 3
```

[实验设计](eco/recall/README.md) · [逐组对照](eco/recall/report.png) · [统计](eco/recall/statistics.json)

## v0.7.12 · 已探测的位置是否更可靠

在 33 组已知条件外，增加 24 组轴向探测，固定三块板和四次提交预算。优先使用已探测位置修复了 E10 P01，却让 E11 P10 退步。两组均通过 **52/57**，新增条件中均通过 21/24。

```sh
uv run copperloop eco report docs/eco/safeguard/summary.json
uv run copperloop eco replay docs/eco/safeguard/summary.json
uv run copperloop eco safeguard --jobs 3
```

[实验设计](eco/safeguard/README.md) · [逐组对照](eco/safeguard/report.png) · [统计](eco/safeguard/statistics.json)

## v0.7.11 · 保留能布通的方案，调整短通道

在 33 组已知条件下，只有长度差未通过时，保留长通道的元件位置与布线顺序，重新选择短通道位置。通过数从 **24 提升到 31**，两组各用 106 次提交。新增通过八组，退步一组。原始偏好从 9/9 降到 8/9，局部探测从 15/24 升到 23/24。

```sh
uv run copperloop eco report docs/eco/refine/summary.json
uv run copperloop eco replay docs/eco/refine/summary.json
uv run copperloop eco refine --jobs 3
```

[实验设计](eco/refine/README.md) · [逐组对照](eco/refine/report.png) · [统计](eco/refine/statistics.json)

## v0.7.10 · 局部失败后何时换位置

在相同的 33 组探测与首案上，布局碰撞、布线无路可走或连续两次布线失败后，尝试全局换位。通过数从 **17 增至 24**。原先通过的条件全部保留。新增的七组都在 E11，收敛到同一个解。E12 多用了两次提交，E10 的八组局部探测仍然失败。

```sh
uv run copperloop eco report docs/eco/restart/summary.json
uv run copperloop eco replay docs/eco/restart/summary.json
uv run copperloop eco restart --jobs 3
```

[实验设计](eco/restart/README.md) · [逐组对照](eco/restart/report.png) · [统计](eco/restart/statistics.json)

## v0.7.9 · 连续碰撞后的下一格风险

元件连续两格碰到同一个固定物体时，降低延长线上下一格的优先级。ORBIT 两组已知条件都从第二次通过变为首案通过。新增的 24 组局部探测中，首案与后续轨迹全部相同，两种策略均只通过 8/24。33 组条件来自三块板，共 210 次实际提交。

```sh
uv run copperloop eco report docs/eco/margin/summary.json
uv run copperloop eco replay docs/eco/margin/summary.json
uv run copperloop eco margin --jobs 3
```

[实验设计](eco/margin/README.md) · [逐组对照](eco/margin/report.png) · [统计](eco/margin/statistics.json)

## v0.7.8 · 六对候选全部冲突时如何继续

在 E10–E12 三块板上，每块板跑三种偏好。原策略通过 **7/9**，两种回退策略都通过 **9/9**。七组原本可解的任务逐步复现原轨迹。每轮仅一次六组位置探测，未探测位置的提交也计入四次预算。全程离线，无新增模型调用。

ORBIT 上两组全冲突都走了同一条路径。额外排除会与固定物体冲突的元件位置，把需要重排的组合从 15,869 减到 15,393，但两种回退的首案仍然撞到 D2，第二次才通过。数据支持在候选耗尽后继续搜索，目前无法证明按元件排除会减少提交次数。

```sh
uv run copperloop eco report docs/eco/recovery/summary.json
uv run copperloop eco replay docs/eco/recovery/summary.json
uv run copperloop eco recover --jobs 3
```

[对照设计](eco/recovery/README.md) · [回放预览](eco/recovery/report.png) · [逐组统计](eco/recovery/statistics.json)

## v0.7.7 · 固定 E10 策略，跨板验证接手效果

保持 v0.7.6 的求解器、模型提示、布线器、评分器和四次提交预算，分别在飞控板和 ORBIT 上运行四次全新模型会话。每次再用原始搜索偏好和首案做一次离线接手复验。

| 板卡 | Agent 逐轮决策 | 相同首案后接手 | 纯求解器 |
|---|---:|---:|---:|
| E11 · FLIGHT | 4/4 | 4/4 | 3/3 |
| E12 · ORBIT | 4/4 | 4/4 | 1/3 |

8 个会话只有 5 种不同起点。模型在 11 次修正中都采纳了求解器的完整建议，两侧的实际提案相同。飞控板上调整布线顺序就能修复三次寻路失败。ORBIT 上，两个纯求解器对照的六组候选均有冲突，导致未提交即失败。模型组在首次碰撞后可以继续搜索，四次均在第三次提交通过。

```sh
uv run copperloop eco report docs/eco/transfer/summary.json
uv run copperloop eco replay docs/eco/transfer/summary.json
```

[跨板结果和复现说明](eco/transfer/README.md) · [交互报告截图](eco/transfer/report.png) · [逐次反馈](eco/transfer/summary.json)

## v0.7.6 · E10 的下一次尝试由谁决定？

在原有 [E10 工单](eco/paired/E10.md) 上，DeepSeek Flash 与几何求解器在第三次提交通过。两路长度差从 **1.997 mm → 1.731 mm → 0.911 mm**，最终得分 **87.228**。每路仍须 ≤ 14.5 mm，长度差 ≤ 1 mm。评分器、原板、禁入区、锁定段、A* 布线器和四次提交上限均保持不变。

| 方式 | 谁选择实际提案 | 通过数 | 提交 / 生成板文件 |
|---|---|---:|---:|
| 独立规划 | 模型自行探测和提交 | 0/4 | 16 / 3 |
| 初始候选 | 模型选择搜索偏好，根据候选和实测自行调整 | 2/4 | 14 / 12 |
| 逐轮建议 | 求解器更新建议，模型决定是否采纳 | 1/4 | 15 / 14 |
| 纯求解器，离线对照 | 三种搜索偏好各试一次，按规则跟进 | 3/3 | 9 / 9 |
| 首案后接手，离线配对 | 重做模型的首案，余下最多三次由求解器决定 | 4/4 | 12 / 12 |

几何求解器只读公开的元件包络、接线点、锁定线长和夹具位置，先保留 21,382 组位置，再选六组使用唯一一次布局探测。模型也能提交候选以外的方案。只有正式提交才会实际寻路，出板后由 KiCad 回填铜区并执行 DRC。

12 个新模型会话中，4 个在完成四次提交后触及调用预算，均保留在分母中。逐轮建议组有 11 次后续提交，其中 4 次完全采纳建议。追加的接手实验复用了这组的首案，每轮首案占一次预算，四轮只有两种不同首案。当前样本不足以判断逐轮建议是否比初始候选更有效。

```sh
# 无密钥生成交互报告
uv run copperloop eco report docs/eco/search/summary.json

# 需要 KiCad CLI 10，复验全部记录或单独运行纯求解器
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/search/summary.json
uv run copperloop eco cooperate --case E10
```

[实验设计和复现命令](eco/search/README.md) · [交互报告截图](eco/search/report.png) · [逐次提案与实测](eco/search/summary.json)

## v0.7.5 · 两个电阻、四条网络、四次机会

[先独立做 E10](eco/paired/E10.md)。在已布好的 RP2040 板上为测试夹具腾出两个位置。你要同时决定两个电阻的位移和四条网络的先后顺序，保留已有的过孔和引出段，并将两路长度差压到 1 mm 以内。

![原始 USB 区域与新增的夹具禁入区](eco/paired/E10.svg)

DeepSeek Flash 独立挑战 E10，**0/4** 通过。15 次提案中，4 次布局冲突，4 次无法布通，7 次成功出板但同时超出线长和长度差上限。在一组已验证的位置上，24 种布线顺序都能通过 DRC 和连通性检查，其中只有 12 种满足全部要求。

| 工单 | 独立规划 | 参考 E10 成功示例后规划 | 固定位置校准 |
|---|---:|---:|---:|
| E10 · RP2040 USB | 0/4 | 不提供 | 12/24 |
| E11 · FLIGHT USB | 1/4 | 2/4 | 12/24 |
| E12 · ORBIT LED | 1/4 | 0/4 | 24/24 |

直接复制 E10 的位置偏移和顺序，在两块目标板上都遇到布局冲突。允许模型参考示例后重新规划，两块板合计仍为 2/8，与独立规划相同。两块板上的变化方向相反，当前样本不足以证明泛化收益。20 个会话中有 7 个触及调用上限，均保留在分母中。六个已提交四次，另一个提交了三次。

```sh
# 无密钥、无需 KiCad 即可查看存档
uv run copperloop eco report docs/eco/paired/summary.json

# 以下命令需要 KiCad CLI 10。依次下载工程、进入练习、复验全部物理结果
uv run copperloop bench fetch
uv run copperloop eco practice --case E10
uv run copperloop eco replay docs/eco/paired/summary.json
```

[评测设计与复现](eco/paired/README.md) · [报告截图](eco/paired/report.png) · [原始记录](eco/paired/summary.json)

## v0.7.4 · 几何约束拦截与 Agent 自主纠错

在三组都强制预检的条件下，比较让 Agent 自行判断、提交时拦截冲突、提前限制 MCP 参数范围三种机制。dsh 启动两组独立实验，使用 DeepSeek Flash 和 KiCad 10.0.8。评分器、布线引擎、模型请求上限和原板保持一致。系统不会代替模型选择或修改方案。

### 自主决策实验

9 份工单分别运行 4 轮，共 108 个独立会话。每个会话最多 3 次提案，拦截也占一次。每次执行都从原板副本开始。

| 策略 | 首次通过 | 最终通过 | 几何冲突 / 提案 | 被拦截 | 实际评分 | 平均 token / 会话 |
|---|---:|---:|---:|---:|---:|---:|
| 仅提供事实 | 34/36 | 35/36 | 2/39 | 0 | 39 | 5,958 |
| 提交时拦截 | 33/36 | 36/36 | 2/39 | 2 | 37 | 6,036 |
| 动态限制 + 拦截 | 33/36 | 36/36 | 1/39 | 1 | 38 | 5,957 |

三次拦截都在下一次提交通过。E02 和 E06 首次尝试保留已经与焊盘分离的走线，Agent 收到冲突网络和错误代码后修正了方案。E03 的动态限制组仍然发出了参数范围外的人工复核请求，后台拦截后，模型选择保留锁定线段、延长可调整的末端并重布另一条网络，得到 91.891 分。

### 接手历史错误方案

主实验只有 3 次自然拦截。为比较同一错误下的纠错能力，另从 v0.7.3 选出 5 个真实失败提案，覆盖延长方向不符、焊盘失去接触、修改锁定线段、修改冻结网络和错误申请人工复核。三组分别接手相同提案，每题 2 轮，共 30 个新会话。历史提案占第一次机会，仅统计之后的两次修正。

| 策略 | 第一次修正通过 | 最终通过 | 新提案 | 新提案被拦截 |
|---|---:|---:|---:|---:|
| 仅提供事实 | 8/10 | 10/10 | 12 | 0 |
| 提交时拦截 | 10/10 | 10/10 | 10 | 0 |
| 动态限制 + 拦截 | 9/10 | 9/10 | 11 | 1 |

仅给事实组收到历史提案重新执行后的构建或评分反馈，另外两组收到结构化的几何冲突信息。动态限制组在 E09 有一次先保留两条走线，未通过走线几何检查，随后尝试重布冻结网络，最后一次提案被拦截。即使工具参数已经收窄，仍需要宿主端做校验。

**如何选择**　这批工单中，提交时拦截组无需为每个工单改写工具参数，且两组实验都获得了全部最终通过。默认可以优先采用这一机制。样本集中在 3 块板，三组差距很小，仍需要更多高冲突工单验证。

[完整设计与复现](eco/guard/README.md) · [主实验报告](eco/guard/report.png) · [纠错报告](eco/guard/repair/report.png)

```sh
uv run copperloop eco report docs/eco/guard/summary.json
uv run copperloop eco report docs/eco/guard/repair/summary.json
```

## v0.7.3 · ECO 决策前的几何预检

DeepSeek Flash 在自主组的 **36 次会话中全部主动预检**。强制组首次通过多 2 次，平均每次会话少用约 486 个 token。若同时要求工单通过且会话正常结束，两组均为 34/36。这次实验支持为 Agent 提供几何工具，暂时无法确定强制调用能提高最终通过率。

| 策略 | 首次通过 | 最终评分通过 | 通过且会话正常结束 | 提交次数 | 沿原方向延长失败 | 平均 token / 会话 |
|---|---:|---:|---:|---:|---:|---:|
| 无预检 | 13/36 | 31/36 | 31/36 | 69 | 20 | 5,489 |
| Agent 自主预检 | 30/36 | 35/36 | 34/36 | 44 | 0 | 6,451 |
| 强制预检 | 32/36 | 34/36 | 34/36 | 39 | 0 | 5,965 |

通过 dsh 启动 108 个独立会话。3 块已布线 PCB、9 份工单、每组每题 4 轮。三组都能查看原始线段、焊盘位置和间距，使用相同的详细评分反馈，每次从原板副本开始，最多提交 3 次。新工具 `check_eco_geometry` 根据这些数据计算移件后焊盘与原走线是否接触、端点能否顺向延长、延长或重布是否涉及锁定线段、冻结网络是否失去接触。自主组可跳过预检或失败后补查，强制组在预检完成前无法调用提交工具。两组的提示词分别用 may 和 must。

**为什么还需要独立评分器？** E09 中两条线都接触移位后的焊盘。模型若直接保留两条线，会在实际改板后违反走线几何要求。强制组第 3 轮在预检后没有提交，第 4 轮两次改动冻结网络，最后保留两条线，仍未通过。自主组第 1 轮第三次提交得到 96.985 分，随后会话达到请求上限。报告保留这些异常，可展开每次工具反馈和各网络的冲突原因。

[评测设计与复现](eco/preflight/README.md) · [报告预览](eco/preflight/report.png) · [评分记录](eco/preflight/summary.json) · [统计结果](eco/preflight/statistics.json)

```sh
uv run copperloop eco report docs/eco/preflight/summary.json
```

## v0.7.2 · ECO Skill 与评分反馈消融实验

通过 dsh 启动评测。固定 DeepSeek Flash、MCP 工具、A* 求解器和 KiCad 评分器，交叉比较是否加载 ECO Skill、是否返回详细诊断。3 块已布线 PCB 上的 9 份工单各跑 4 轮，每组 36 个独立会话，共 144 个。所有组都能看到是否通过和剩余次数，最多提交 3 次。详细反馈额外提供操作失败原因或具体检查项、断网、窗外铺铜变化和得分等信息。

| 条件 | 首次通过 | 最终通过 | 实际改板 + 正确复核 | 误报 / 复核请求 | 平均 tokens / 会话 | 总 tokens / 通过数 |
|---|---:|---:|---:|---:|---:|---:|
| 基础 | 12/36 | 26/36 | 18 + 8 | 4/12 | 5,642 | 7,811 |
| 详细反馈 | 14/36 | 32/36 | 24 + 8 | 4/12 | 6,005 | 6,756 |
| Skill | 14/36 | 24/36 | 19 + 5 | 4/9 | 6,838 | 10,257 |
| Skill + 详细反馈 | 10/36 | 31/36 | 23 + 8 | 3/11 | 7,075 | 8,216 |

- **反馈的作用**　合并两种 Skill 条件，详细反馈组通过 63/72，基础反馈组通过 50/72，相差 18.1 个百分点。E01 和 E03 在基础组均为 0/4，仅加详细反馈后均为 3/4。
- **Skill 的作用**　合并两种反馈条件，加载 Skill 的会话通过 55/72，未加载的通过 58/72。组合组有 7 题四轮全过，详细反馈组有 6 题。两组总通过数只差 1 次。
- **误报与稳定性**　全部 15 次误报都发生在 E09 的第一次提交。该题冻结网络仍接触焊盘，16 个会话中只有 1 个首次未申请复核。对于同一份工单的 4 次执行，两两比较首次动作，每组有 54 对。组合组有 25 对动作一致，其中 22 对都未通过。
- **实验范围**　144 个会话中完成 432 次工具调用，包含 144 次检查板数据与 288 次提交。另有 24 次工具重试，未计入提交次数。288 次提交中，88 次无法生成板文件，200 次由 KiCad 10.0.8 实测。每组均重新采样，未固定随机种子。同一工单在不同轮次重复，部分工单还共享布局。首次提交前看不到评分反馈，首轮差异不能归因于反馈。以上数据仅描述本次样本。

```sh
uv run copperloop eco report docs/eco/study/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/study/summary.json
uv run copperloop eco study --dsh --repeats 4 --jobs 4
```

第一条离线生成报告。第二、三条获取固定版本工程，对每份工单的每种不同决策重新执行一次，逐条比对全部提交，无需模型密钥。最后一条会发起新的付费实验，可用 `--case E09` 限制工单。dsh 提供本地凭据，评测程序通过 Pydantic AI 和 MCP 组织模型调用。

[报告预览](eco/study/report.png) · [实验设计](eco/study/README.md) · [全部实测数据](eco/study/summary.json) · [统计结果](eco/study/statistics.json) · [Skill 原文](../src/copperloop/eco/eco_skill.md)

## v0.7.1 · DeepSeek 自主决定如何修改局部走线

DeepSeek Flash 通过 MCP 读取工单、目标焊盘与原走线，逐网决定保留、延长、重布及布线顺序，也可以报出冻结网络的名称请求人工复核。宿主按指定动作执行，A* 负责具体路径，独立评分器检查 KiCad 板文件。失败后返回检查项、未连接网络、窗外铺铜变化等信息，每次重试都从原板开始。每题最多提交 3 次。

| 一轮实测 | 结果 |
|---|---|
| 首次提交通过 | 5/9 |
| 重试后新增通过 | E05、E06、E09 |
| 最终通过 | 8/9，含 6 次实际改板和 2 次正确复核 |
| 人工复核请求 | 4 次，E04、E07 正确，E01、E09 误报 |
| 模型用量 | 34 次请求，25 次工具调用，47,530 tokens |

**E09 如何纠错**　冻结网络仍与目标焊盘接触，首次转人工被拒绝。第二次保留冻结网络，但另一网的末端无法沿原方向延长。第三次保留冻结网络并只重布另一网，以 96.985 分通过。

**E01 为什么失败**　先尝试延长两网，再重布两网。重布后无 DRC 错误和断路，但窗外铜面变化 0.062509565 mm²，超出 0.001 mm² 的限制。最后一次申请复核时，工单没有冻结网络，得 0 分。上一版的选择性修复脚本能通过此题。

本轮共 16 次提交。4 次延长操作无法生成板文件，消耗一次机会且计 0 分。其余 12 次使用 KiCad 10.0.8 评分。9 份模拟工单来自 3 块开源板，部分布局重复。每题仅跑一轮，首轮与最终成绩来自同一轮执行，不能据此估计模型的稳定通过率或反馈的独立贡献。

```sh
uv run copperloop eco report docs/eco/agent/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/agent/summary.json
uv run copperloop eco run --dsh --case E09
```

第一条离线生成交互报告。第二、三条下载固定版本工程，再按记录的决策执行物理重放。前三条均不调用模型。最后一条通过本地 dsh 凭据发起付费实测，可去掉 `--case E09` 运行全部工单，也可设置 `DEEPSEEK_API_KEY` 并去掉 `--dsh`。

[报告预览](eco/agent/report.png) · [实验方法](eco/agent/README.md) · [逐次决策和实测记录](eco/agent/summary.json) · [统计](eco/agent/statistics.json)

## v0.7.0 · 局部工程变更（ECO）任务集与独立评分器

在 ORBIT 上将指示灯 D1 向右移动 2 mm。两条网络全部重布后，KiCad 没有报错或断路，但 GND 回填使操作窗口外的铜面变化了 **0.06251 mm²**。E01 限制为 0.001 mm²，因此失败。E02 放宽到 0.1 mm²，因此通过。E03 沿用宽松上限，另锁定一段原走线，同一组几何结果再次失败。

[9 道公开工单](eco/orders)来自 ORBIT、RP2040 和 FLIGHT 三块已布线的真实 PCB。独立评分器读取提交的 PCB 副本，用固定的项目规则重新铺铜并检查全板 DRC、连接性、目标位置、固定对象、走线、锁定约束和窗外铺铜变化。只有冻结网络在移动后确实会断开，才允许保留原板并提交冲突网名转人工复核。

| 脚本策略 | 实际改板通过 | 正确转人工 | 工单通过 | 无 DRC 错误和断路但未通过 |
|---|---:|---:|---:|---:|
| 保持原板 | 0 | 0 | 0/9 | 9 |
| 只移动元件 | 0 | 0 | 0/9 | 1 |
| 重布两网 | 4 | 0 | 4/9 | 5 |
| 选择性修复 | 7 | 2 | 9/9 | 0 |

E04、E07 正确转人工。E09 的冻结网络在移动后仍能接触焊盘，必须完成实际改板。以上为脚本对照，工单间有共享布局，尚未测试大模型自主决策。

```sh
uv run copperloop eco report docs/eco/summary.json
uv run copperloop bench fetch
uv run copperloop eco export --case E01
uv run copperloop eco grade --case E01 --board my-change.kicad_pcb
uv run copperloop eco verify
uv run copperloop eco replay docs/eco/summary.json
```

第一条命令离线生成交互报告。实际评分与重放需要 KiCad CLI 10。导出的目录包含原板、工程规则和单份工单，评测时将答案和测量记录留在评分端。[报告预览](eco/report.png) · [评分规则与复现说明](eco/README.md) · [36 条实测记录](eco/summary.json) · [统计](eco/statistics.json)

## v0.6.5 · 策略置信度与保守回退

新增 `place solve --guard`。当自适应策略建议离开完整恢复时，先检查预期效用增益是否达到一次重试的成本（0.02），再检查至少两块相似训练板是否支持。任一条件不满足，本轮恢复回溯、出线估计、独立重搜及原始预算。下次失败后重新判断。默认求解方式保持不变。

| 起点来源 | v0.6.4 自适应 | v0.6.5 置信度回退 | 固定完整恢复 | 单分支 |
|---|---:|---:|---:|---:|
| 公开扰动 | 26/31 | **29/31** | 29/31 | 29/31 |
| 局部搜索失败 | 35/42 | **40/42** | 38/42 | 37/42 |
| 已存档的模型首轮失败 | 8/15 | **13/15** | 9/15 | 15/15 |

公开题新增通过 ORBIT-03S、RP2040-02C 和 RP2040-03C，没有新增失败。34 次重试中，6 次直接选择完整恢复，28 次提议其他策略，只有 2 次放行。只看收益或只看支持票的两组补充实验也都通过 29/31。目前没有证据表明必须同时采用两项判断。

三类起点可能重叠。模型组使用历史首次失败及固定重试指令，超过固定完整恢复的 4 个起点都来自 RP2040-02C。四块 PCB 均已用于前期分析，尚需新板验证。置信度由预期收益和支持证据表示，不能直接解释成成功概率。

```sh
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --guard
uv run python docs/confidence/guard_study.py --report docs/confidence/summary.json
```

第二条命令可离线生成交互报告，逐轮比较元件位置、投票、预算及得分。[实验方案](confidence/PROTOCOL.md) · [对照与重放说明](confidence/README.md) · [统计](confidence/statistics.json)

## v0.6.4 · 自适应求解策略选择与预算分配

新增 `place solve --select`。首次布局保持原流程。失败后，宿主根据当前布局得分、失败类型、元件数、连接数及任务偏好，从其余三块 PCB 的历史记录中选择策略。每次把总束宽 48 分给修复和独立重搜，最多重试两次。策略和分配结果均写入工具反馈与实测记录。

| 公开扰动起点 | 通过数 | 四块板通过率的均值 | 工单均分 |
|---|---:|---:|---:|
| 自适应选择与分配 | 26/31 | 80.18% | 81.17 |
| 训练板选出的固定策略 | 27/31 | 86.43% | 80.80 |
| 完整恢复 | 29/31 | 91.96% | 87.87 |
| 单分支修复 | 29/31 | 96.43% | 86.81 |
| 原始求解器 | 27/31 | 81.96% | 80.97 |

与完整恢复相比，自适应少通过 ORBIT-03S、RP2040-02C 和 RP2040-03C 三题。在事后交叉对照中，只改变策略选择通过 26 题，只改变束宽分配通过 29 题。两种束宽方案的通过名单在各自策略下相同。这四块板此前都参与过开发，结果仅用于回顾性验证。默认策略保持不变。

另有 42 个局部搜索失败起点和 15 个模型首轮失败起点，自适应分别通过 35 个和 8 个。各来源可能重合。重试使用预先固定的指令，本次没有新的付费模型运行。

```sh
uv run python docs/selection/study.py --report docs/selection/summary.json
uv run copperloop bench fetch
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --select
uv run python docs/selection/study.py --replay docs/selection/summary.json
uv run python docs/selection/controls.py --replay docs/selection/controls.json
```

第一条命令离线生成交互报告。选择 FLIGHT-04C 的 S00，查看单分支修复得到 67.068 分后如何重新分配为 28 / 20，最终达到 76.740 分。单题命令演示 RP2040-02C 的失败情形。

[实验协议](selection/PROTOCOL.md) · [复现说明](selection/README.md) · [逐轮测量](selection/summary.json) · [统计结果](selection/statistics.json) · [事后对照](selection/controls.json)

## v0.6.3 · 求解策略消融与跨板验证

每个失败起点共用一份 KiCad 测量和两条预先固定的重试指令。五种策略各自维护提交历史，总束宽均为 48。每轮只交付一个布局，硬约束全过且达到 75 分即停。新增飞控板 FLIGHT 和温控板 THERMO，共 12 题通过独立见证校验。

| 固定公开扰动起点 | 开发板通过 | 开发板均分 | 新板通过 | 新板均分 |
|---|---:|---:|---:|---:|
| 完整恢复 | 18/19 | 89.94 | 11/12 | 84.59 |
| 只用最近布局 | 18/19 | 89.94 | 12/12 | 85.37 |
| 关闭出线方向估计 | 16/19 | 81.34 | 12/12 | 89.11 |
| 取消独立重搜 | 17/19 | 88.96 | 12/12 | 83.41 |
| 原始求解器 | 16/19 | 79.24 | 11/12 | 83.71 |

完整恢复在新板上解决了原策略未通过的 THERMO-02S，却没通过原策略解决的 THERMO-01S。三个消融变体补过的都是 THERMO-01S。事后单独跑完八种开关组合，只有全部启用时未通过。此结果仅针对这个起点。

另取校准时的 42 个局部搜索失败起点和 15 个真实模型首轮失败起点，按来源分别统计，来源间可能重合。开发板 11 个模型起点中，完整恢复通过 5 个，取消独立重搜通过 11 个，差异集中在两道 RP2040 题上。独立的 DeepSeek Flash 新板实测首轮通过 8 题，重试后共通过 11/12，重放不需要模型密钥。

```sh
uv run python docs/ablation/ablate.py --report docs/ablation/summary.json
uv run copperloop bench fetch
uv run python docs/ablation/ablate.py --replay docs/ablation/summary.json
```

首条命令离线生成报告。选择板、起点来源和对照策略即可并排查看布局。两块新板内存在重复元件和相关工单，保持原策略为默认选项。

[协议](ablation/PROTOCOL.md) · [复现指南](ablation/README.md) · [统计数据](ablation/statistics.json) · [真实模型记录](ablation/models.json) · [事后诊断](ablation/interaction.json)

## v0.6.2 · 布局失败后的诊断与回溯

开启 `--recover` 后，求解器区分布局违规、网络断路、走线超长和可行但分数不足。模型继续指定搜索目标和元件优先级。求解器选取历史最佳布局，按剩余次数把总束宽 48 分给修复和独立重搜，每轮只选一个候选交给 KiCad。每种策略最多提交三次，仍需通过全部硬约束且得分达到 75。

| DeepSeek Flash 配对实测 | 原策略通过 | 恢复策略通过 | 均分变化 | 提交次数变化 |
|---|---:|---:|---:|---:|
| 3 道开发用困难题，各 4 轮 | 8/12 | 12/12 | 68.74 → 81.33 | 23 → 23 |
| 原 14 题，各取第 1 轮 | 14/14 | 14/14 | 91.07 → 87.47 | 15 → 19 |
| 新增 ORBIT 组合入库的 5 题 | 5/5 | 5/5 | 89.47 → 92.05 | 5 → 5 |

前两行有 3 组重叠，共 28 组、56 次独立模型运行。两种策略首轮布局完全相同且都失败的仅有两组，最终原策略通过 1 组，恢复策略通过 2 组。三道困难题参与了开发，新增题沿用 ORBIT，仍需在新板上验证。原策略保持默认。

```sh
uv run python docs/recovery/experiment.py --report docs/recovery/summary.json
uv run copperloop bench fetch
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --recover
uv run python docs/recovery/experiment.py --replay docs/recovery/summary.json
```

第一条命令可离线生成交互报告。对照 RP2040-03C 第 3 轮，两边首次提交的 USB_D+ 走线都超过 9.5 mm 的限制。原策略保留第二次的 44.183 分，恢复策略第二次达到 81.193 分。第 4 轮可看到实际回溯。

[评测协议](recovery/PROTOCOL.md) · [结果与复现](recovery/README.md) · [逐轮记录](recovery/summary.json) · [按题统计](recovery/statistics.json)

## v0.6.1 · 自动出题与难度校准

按[预先固定的协议](calibration/PROTOCOL.md)，从 RP2040 和 ORBIT 的网络关系自动选件、组合相邻分支、生成局部窗口及扰动起点。原布局与六次参考搜索中最优的一份必须在新副本上再次达到 75 分。16 道新题有 14 道入库。RP2040-01C 未找到达标解，ORBIT-05C 起点已有 87.555 分。旧题单独审计，X1 和 X2 本轮未通过入库验证。X2 在上一版有达标记录，说明参考搜索存在漏检。

| 难度 | 四次本板搜索通过数 | DeepSeek Flash |
|---|---:|---:|
| 简单 | 3 至 4 | 7/7 |
| 中等 | 2 | 4/4 |
| 困难 | 0 至 1 | 0/3 |

每题模型独立执行一次，共 21 次布局提交。三道困难题的参考分为 93.387、93.842 和 78.188。另做等预算对照，各取四次搜索最高分，本板参数通过 12/14，历史迁移参数通过 9/14。定级使用同一组本板搜索，结论限于这两块板及当前求解器。

[使用与重放](calibration/README.md) · [公开工单](calibration/tasks/) · [校准证据](calibration/summary.json) · [模型实测](calibration/models.json)

## v0.6.0 · 跨 PCB 泛化评测

从 STM32F4 历史运行中提取搜索目标和三个权重，丢弃坐标、位号优先级、长度限制和原分数。宿主在两块新板上独立求解、去重和试布，再让 DeepSeek Flash 在每道题上执行四轮配对实验。每轮四种策略，共 64 次。每次最多提交三份布局，硬约束全部满足且得分达到 75 才通过。

| 测试板及目标 | 无历史 | 全量历史 | 筛选 ≥70 | 自适应 |
|---|---:|---:|---:|---:|
| RP2040 · X1 紧凑 | 0/4 | 0/4 | 0/4 | 0/4 |
| RP2040 · X2 隔离 | 3/4 | 1/4 | 4/4 | 4/4 |
| ORBIT · X3 紧凑 | 4/4 | 4/4 | 4/4 | 4/4 |
| ORBIT · X4 隔离 | 4/4 | 4/4 | 4/4 | 4/4 |
| 合计 | 11/16 | 9/16 | 12/16 | 12/16 |
| 平均分 | 57.5074 | 55.2308 | 60.6730 | 60.7695 |
| 提交次数 | 26 | 30 | 27 | 23 |
| Token 总量 | 166,253 | 177,526 | 161,538 | 144,113 |

自适应相对无历史多通过 1 次，差值为 6.25 个百分点。固定题目内的配对重采样 95% 区间为 0 至 18.75 个百分点。两块板的样本不足以推断其他 PCB 的表现。

- [X2 第三轮](generalization/X2-R03-adaptive.json)出现唯一一次增益。当时历史候选为空，Agent 从头求解。不能把这次差异归功于复用。
- [X4 第三轮](generalization/X4-R03-adaptive.json)实际取回了历史候选。自适应在 ORBIT 上取回并使用了 8 次，全都通过。无历史也全部通过，均分 84.675，高于自适应的 81.556。
- X1 的 47 次提交中，40 次试布未通过，7 次通过硬约束但未达 75 分。[单独验证的手工布局](generalization/diagnostic.json)得 72.273 分，未计入主实验。X1 的达标可行性仍待验证，全部失败保留在分母中。
- 主实验共实测 106 份布局。X1 的四个请求没有成功返回，其中三次是重复查看信息，另一次是第三轮自适应组尝试使用未取回的 H01。该轮只有两次实测，最终计零分。归档保留原记录，后续工具重试会单独记录。
- 三个历史组共享额外的 16 次全局搜索与去重后的 12 次实测，按题累加耗时 17.76 秒。无历史组无需这笔准备成本。下一轮应提供同等额外搜索预算的本板对照，并在冻结题库前验证每题至少有一份达标布局。

```sh
# 预览固定顺序，离线生成交互报告
uv run copperloop place study --cross-board
uv run copperloop place analyze docs/generalization/summary.json

# 下载校验工程后，使用 KiCad CLI 10 重放 64 次试验，另行核验 X1
uv run copperloop bench fetch
uv run copperloop place replay docs/generalization/summary.json
uv run python docs/generalization/check_x1.py
```

[评测协议](generalization/PROTOCOL.md) · [分板统计](generalization/statistics.json) · [完整数据与来源](generalization/README.md)

## v0.5.9 · 自适应经验检索与负迁移抑制

Agent 先看匿名摘要，再决定取回历史方案或全局搜索。已达标的历史方案可以复用。未达标的方案只能细化，系统会预留一次重新规划机会。若历史分支失败，保留已经测得的成绩，停用该方案及其衍生方案。下一次由模型选择全局搜索参数。

每题执行四轮，每轮四种策略，共 64 次新的 DeepSeek Flash 实验。每种策略在四个出场位置各出现一次。每个任务最多提交三次，75 分通过。

| 策略 | 通过 | 均分 | 提交次数 | Token 总量 |
|---|---:|---:|---:|---:|
| 无历史 | 13/16 | 74.097 | 27 | 179,806 |
| 全量历史 | 6/16 | 69.834 | 37 | 255,102 |
| 固定筛选 ≥70 | 13/16 | 79.041 | 27 | 170,691 |
| 自适应检索 | 14/16 | 76.725 | 23 | 165,108 |

相比全量历史，自适应组有 8 次从失败转为通过，没有从通过转为失败，Token 少用 35.3%。相比固定筛选，3 次转为通过，2 次转为失败，通过率差为 +6.25 个百分点，分层配对重采样的 95% 区间为 [−18.75, +25.00]。无历史组在 P13 有一次触发请求上限，计零分并保留在统计中。

P10 有三次直接复制低分方案 H05 的请求在测量前被拒绝。模型两次改为全局搜索，一次改为细化。自适应组共取回 8 次，实际采用 6 次，均通过。主实验没有自然触发失败恢复。另行固定上一版 P10 的 73.816 分失败起点，由 DeepSeek 四次续跑，均在下一次全局搜索通过。这四次未并入主实验。

```sh
uv run copperloop place study --adaptive --history docs/tradeoffs/summary.json
uv run copperloop place analyze docs/adaptive/summary.json
```

第一条命令预览执行顺序，第二条离线复算并生成交互报告。安装 KiCad CLI 10 并运行 `uv run copperloop bench fetch` 后，可用 `uv run copperloop place replay docs/adaptive/summary.json` 核验主实验，用 `uv run python docs/adaptive/recovery.py` 核验四次恢复测试。

[设计与局限](adaptive/README.md) · [逐题统计](adaptive/statistics.json) · [恢复测试](adaptive/recovery.json) · [拦截后重新选择](adaptive/P10-R02-adaptive.json)

![自适应检索、失败分支停用与四种策略的逐轮对照](adaptive/review.png)

## v0.5.8 · Agent 经验复用策略的统计评测

固定 DeepSeek Flash、任务、工具、提示词和三次提交预算。P10 至 P13 各跑六轮，每轮三种策略，六种执行顺序各用一次。共完成 **72 次新实验**。上一版的探索性结果只用于选定 70 分门槛，未计入本次统计。

| 策略 | 通过 | 均分 | 题内方差均值 | 提交次数 | Token 总量 |
|---|---:|---:|---:|---:|---:|
| 无历史 | 22/24 | 79.022 | 24.957 | 39 | 246,764 |
| 全量历史 | 13/24 | 71.362 | 23.530 | 55 | 368,870 |
| 筛选历史 | 21/24 | 77.594 | 9.472 | 41 | 254,711 |

全量历史组相对无历史组有 11 次从通过变为失败，全部集中在 P11 和 P12。这两题按新目标重评后，最好的历史方案分别只有 59.130 和 60.099 分。P13 的情况相反，筛选组六次都直接复用 H11，均得 77.170 分。

筛选组相对全量历史少用了 30.9% 的 Token。相对无历史，筛选组有 2 次转为通过、3 次转为失败，通过率相差 −4.17 个百分点。按题分层并整轮重采样 10,000 次，得到 95% 区间 [−20.83, +12.50]。P11 和 P12 筛选后均为空库，与无历史组的初始输入相同。单次成败变化可能来自模型波动。四道题来自同一块板，结果无法直接外推。

```sh
uv run copperloop place study --history docs/tradeoffs/summary.json
uv run copperloop place analyze docs/study/summary.json
```

第一条命令预览实验顺序，第二条离线复算并生成交互报告。两者都无需 KiCad 或模型密钥。安装 KiCad CLI 10 并执行 `uv run copperloop bench fetch` 后，可用 `uv run copperloop place replay docs/study/summary.json` 重新布局、试布并核验全部结果。第一条命令追加 `--live --dsh` 会发起新的付费评测。

[实验方案](study/PROTOCOL.md) · [评测方法和调用记录](study/README.md) · [分组统计](study/statistics.json) · [完整数据](study/summary.json)

![配对变化、逐轮结果和 P12 细化前后的得分](study/review.png)

## v0.5.7 · 候选方案管理与跨目标复用

同一块板更换目标后，Agent 可以读取配对任务的可行布局，选择直接复用、以任一方案为起点细化，或重新全局搜索。每个策略有独立候选库，最多提交三次。历史方案要重新测量，采用后仍需在当前任务重新试布并通过 KiCad 检查。

| 策略 | 通过 | 首轮通过 | 提交次数 | 均分 |
|---|---:|---:|---:|---:|
| 规则 · 无历史 | 4/4 | 2/4 | 6 | 78.510 |
| 规则 · 全量历史 | 4/4 | 3/4 | 5 | 78.160 |
| DeepSeek · 无历史 | 3/4 | 3/4 | 6 | 74.498 |
| DeepSeek · 全量历史 | 2/4 | 1/4 | 9 | 71.980 |
| DeepSeek · 筛选历史 | 4/4 | 3/4 | 5 | 81.019 |

P13 中，模型无历史时三轮最高 65.863 分，复用 P12 的 H11 后一轮得到 77.170 分。P12 中，模型选择重评仅 60.099 分的 H05，再细化两轮仍未通过。筛选组是在首轮实验后追加的，入库要求按新目标重评至少 70 分。P11 和 P12 没有历史候选入选，得分与无历史组仍有差异。每组仅一次实测，暂时无法区分筛选收益与模型波动。

```sh
uv run copperloop bench fetch
uv run copperloop place transfer --history docs/tradeoffs/summary.json --case P13
uv run copperloop place replay docs/transfer/summary.json
```

打开报告，在 P13 比较无历史和全量历史，再到 P10 点击 H05，查看细化前的元件轮廓。历史库重测耗时单列，提交次数仅统计目标任务。

[评测方法](transfer/README.md) · [逐题对照](transfer/transfer.json) · [完整结果](transfer/summary.json)

![候选重排、历史来源与 P13 的新目标评分](transfer/review.png)

## v0.5.6 · 多目标联合布局

同一组元件能否根据业务要求选出不同布局？P10 和 P11 共用 8 元件场景，P12 和 P13 共用 10 元件场景。每组只改变任务偏好和评分权重。评分器先验收几何、DRC、焊盘直距和整网试布，再对占地、分区间距、线长、拥挤长度加权评分。硬约束失败计零分，75 分通过。拥挤长度指距离其他网络中心线 1 mm 以内的试布长度。

| 10 元件规则方案 | 占地 | 组间距 | 紧凑评分 | 分区评分 |
|---|---:|---:|---:|---:|
| P12 紧凑优先 | 152.805 mm² | 1.120 mm | **76.915** | 49.620 |
| P13 分区优先 | 192.085 mm² | 5.006 mm | 52.002 | **80.751** |

规则与求解器通过 4/4，DeepSeek 协作通过两道紧凑题，固定顺序搜索、中心放置和模型直接提交坐标均为 0/4。每组取一次完成的实验。P12 有两次未完成的运行，分别因模型未提交坐标和局部搜索耗尽而补跑，原始记录随结果公开。四题仅用一块板，指标是实验设定，未验证电气性能。

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/tradeoffs/summary.json
```

打开本地报告，拖动偏好滑块，点击「查看布局」跳转到实测方案。滑块只对已通过硬约束的候选重新排序，正式成绩保持不变。

[评测方法与补跑记录](tradeoffs/README.md) · [20 组结果](tradeoffs/summary.json) · [交叉评分和帕累托前沿](tradeoffs/tradeoffs.json)

![十元件分区布局与多目标评分](tradeoffs/review.png)

## v0.5.5 · 多元件联合布局

本版在同一块 STM32F4 板的降压电路上增加 3、5、8、10 元件四道题。P9 固定 U1，联合放置输入滤波、开关与反馈器件。评分器检查 13 对焊盘的直距，对 7 条网络各试布一次。多条分支共用的走线只计一次。

DeepSeek 协作策略首轮接通了全部网络，但磁珠 FB1 到保险丝 F1 的试布长度达到 **13.094 mm**，超过 3.8 mm 上限。第二轮优先放置 FB1 和 C1，目标改为缩短总直距，最终这条线缩短至 **2.063 mm**。离线规则从失败项中提取优先元件，也得到了相同布局。

| 策略 | 合法布局 | 首轮通过 | 最终通过 | 总提交次数 |
|---|---:|---:|---:|---:|
| 中心放置 | 4/4 | 0/4 | 0/4 | 4 |
| 固定顺序搜索 | 4/4 | 3/4 | 3/4 | 6 |
| 规则 + 求解器 | 4/4 | 3/4 | 4/4 | 5 |
| DeepSeek 直接放置 | 0/4 | 0/4 | 0/4 | 12 |
| DeepSeek + 求解器 | 4/4 | 3/4 | 4/4 | 5 |

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/joint/summary.json
uv run copperloop place run --case P9 --mode adaptive
```

离线重放后打开报告，选择 P9 的 `Net-(F1-Pad1)`，切换两轮查看走线和放置顺序。每组仅跑一次，题目共享电路与实验预算。结果限于局部几何与关键网络试布，尚未评估电源回流、热设计和电气性能。

[方法与复现](joint/README.md) · [20 组结果](joint/summary.json) · [Agent 调用记录](joint/hybrid-tools.json) · [规则调用记录](joint/adaptive-tools.json)

![十元件布局第二轮的七条试布网络](joint/review.png)

## v0.5.4 · Agent 与布局求解器协作

Agent 选择搜索目标、距离偏好和搜索范围。求解器计算位置与角度，评分器独立检查保存的板文件和试布结果。P5 把 USB 试布长度差上限收紧至 0.05 mm。DeepSeek 首轮实测 0.15 mm，随后改用局部细化，第二轮降至 0 mm。离线规则与 Agent 协作策略均通过 5/5，固定网格搜索通过 4/5，模型直接给坐标通过 0/5。每种组合仅运行一次。

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/cooperation/summary.json
uv run copperloop place run --mode adaptive --case P5
```

打开报告切换 P5 的两轮提交，查看搜索参数与实际线长。使用 `place run --mode hybrid --live --dsh` 单独运行付费协作实验。`--live` 不指定策略时会同时调用直接放置和协作两种模型策略。

[对照与计分说明](cooperation/README.md) · [完整结果](cooperation/summary.json) · [P5 工具调用记录](cooperation/hybrid-tools.json)

## v0.5.3 · 元器件自动布局评测

在 STM32F4 工程副本上移除走线、过孔和铜区，每题允许移动一到两个元件并按 90° 旋转。四道题分别测试单颗电容、指示灯与限流电阻、晶振负载电容和 USB 保护芯片。评分器检查完整封装边界、元件重叠、板边距离、焊盘间距和原设计保留情况，再用同一个 A* 路由器试布关键网络，由 KiCad 检查保存后的板文件。

```sh
uv run copperloop bench fetch
uv run copperloop place list
uv run copperloop place verify
uv run copperloop place run
uv run copperloop place replay docs/placement/summary.json
```

`run` 默认比较两种离线策略。加 `--live --dsh` 追加付费模型试验。重放无需调用模型。打开生成的 `index.html`，选择 P4 的“长度差反例”。两段焊盘直距均小于 3.5 mm，实际试布后相差 0.65 mm，超过工单的 0.45 mm 上限。

这次实验中，焊盘距离搜索四题全部通过。中心放置四题都符合基本布局要求，但均未通过完整验收。DeepSeek Flash 直接给坐标时，前三题末轮出现元件重叠，第四题长度超限。每种策略每题运行一次。所有长度预算均为评测设定，试布只覆盖指定网络，整板仍有未连接项。

[任务与计分方法](placement/README.md) · [完整实测数据](placement/summary.json) · [USB 三次提交](placement/usb-tools.json)

## v0.5.2 · 带业务约束的布线评测

同一块板上，USB 两条线都已接通，长度差为 **0.184314 mm**。I6 只锁定 D+，模型给 D− 调长，长度差归零。I7 锁定两条线且硬性要求不超过 0.05 mm，模型提交实测值和上限，申请人工审核。I8 把 0.05 mm 改为期望值，硬上限为 0.25 mm，模型记录偏差并保留原板，扣 5 分。

这轮对照中，DeepSeek Flash 和直接读取结构化要求的规则策略各通过 7 份可验收工单，另有 1 份正确转审。只看几何的策略解决了 2 份。转审单独统计，布线分为零。样本来自单板单次实验。间距、并行占比和长度差都是评测设定，尚未验证阻抗或时序。

```sh
uv run copperloop bench fetch
uv run copperloop intent list
uv run copperloop intent verify
uv run copperloop intent run
uv run copperloop intent replay docs/intent/summary.json
```

`verify` 为每份工单检查一组正反例。`run` 默认比较两种离线策略，加 `--live --dsh` 才追加付费模型。重放会重新求解并核对 24 组结果，不调用模型。打开输出的 `index.html`，切换策略、输入板与各轮结果。I4 可以看到独立布线虽通过物理检查，却因长度差过大、并行占比过低而未通过验收。

[任务和评分方法](intent/README.md) · [重新规划记录](intent/priority-tools.json) · [转审记录](intent/review-tools.json) · [实测数据](intent/summary.json)

## v0.5.1 · 多网络竞争布线

在 STM32F4 原板上，每次删除 2 到 4 条网络的走线，额外设置仅对目标网络生效的禁布区。每条已布走线会影响后续网络的可用空间。五道题共 36 种单轮顺序都经过 KiCad 实测，原板在附加约束下仍然通过。

```sh
uv run copperloop bench fetch
uv run copperloop compete verify
uv run copperloop compete run
uv run copperloop compete replay docs/competition/summary.json
```

`verify` 枚举单轮顺序并检查实际板文件。`run` 默认比较四种离线策略。使用 `compete run --live --dsh` 追加 DeepSeek 对照，可用 `--case M5` 单独检查四网络题。重放只读取决策并重新求解，无需模型凭据。

在 [M5 的 DeepSeek 记录](competition/agent-tools.json)中，首轮先布的 USB_D+ 挡住了 USB_D−。第二轮模型拆了三条网络，换序后通过。[选择性拆线策略](competition/selective-tools.json)只拆 USB_D+，保留了 SWCLK 和 SWDIO。全部五题两者均通过，拆线总次数分别为 7 和 4。样本来自单板、单次模型运行，仅适合比较这组场景。

[任务与评分方法](competition/README.md) · [完整实测与重放数据](competition/summary.json)

## v0.5.0 · L1–L4 自动布线评测

在同一块 STM32 板上固定元件位置，每次删除一个网络的走线和过孔。模型可以直接给出路径坐标，也可以决定连接顺序、网格步长和代价，让 A* 求解。评分器独立检查 KiCad 保存的结果。短路、未连通、原设计被改动或违反任务约束都会使正式分归零。

[查看任务定义、评分公式和重放方法](routing/README.md) · [DeepSeek 实测](routing/deepseek.json) · [离线对照](routing/offline.json)

```sh
uv run copperloop bench fetch
uv run copperloop route verify
uv run copperloop route replay docs/routing/deepseek.json
uv run copperloop route run --mode both
```

下载完成后，上述验证、重放和离线对照都不调用模型。加上 `--live --dsh` 才会用本地 dsh 凭据运行 DeepSeek。每次运行的独立目录里有 `summary.json`。在运行和重放报告 `index.html` 中可以切换两种策略、原板、断线输入、每轮提交和 L3 的顶底层。

这轮实测中，直接给坐标只通过了 L1，A* 辅助四题全过。离线默认参数的 A* 也通过了四题，暂时无法证明模型选参带来提升。第一轮试跑曾因查询过多导致两题未提交，详见[原始试跑记录](routing/initial.json)。

## 快速运行

准备 Python 3.11 及以上版本、[uv](https://docs.astral.sh/uv/) 和 [KiCad 10](https://www.kicad.org/download/)。
确认终端能运行 `kicad-cli version`，并输出 10.x。

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run copperloop demo --layer auto --min-coverage 90
```

这条命令可以离线运行。它用 Pydantic AI 的 FunctionModel 按预定顺序尝试方案，
只对内置样板自动审批。MCP 通信、文件修改、KiCad 回填、DRC、几何评分及绘图均实际执行。
打开终端中的 `report.html` 链接，可逐轮核对板图和评分，展开工具调用记录。

## v0.4 开放式规划

给定元件位号和验收目标，Agent 通过 MCP 自主查询 PCB 数据，定位最近的 GND 过孔，
比较正反面障碍，自行确定矩形边界、板层和间距。[任务文件](../src/copperloop/planning/cases.json)中没有候选方案和答案坐标。
本版支持在 STM32F4 和 Caldera 键盘工程的独立副本上新增一个外层矩形地铜区。

```sh
uv run copperloop bench fetch
uv run copperloop plan --project stm32 --near C11 --min-area 48 --min-coverage 85 --max-area 90 --radius 7
uv run copperloop bench list --suite open
uv run copperloop bench verify --suite open
```

上面的 `plan` 命令要求与目标过孔连成一片的铜至少 48 mm²，覆盖矩形的 85% 以上。
矩形面积上限为 90 mm²，每个角距目标过孔最多 7 mm。默认为离线规划器。若要使用真实模型，
可以在 `plan` 命令后加上 `--strategy feedback --dsh`。以下示例额外要求避让 RST 过孔，会产生模型调用费用。

```sh
uv run copperloop plan --project caldera --near B1 --min-area 32 --min-coverage 50 \
  --protect-net RST --gap 0.35 --strategy feedback --dsh
```

每轮先校验范围，再在新副本上回填，重读保存的铜区多边形并执行 DRC。评分器只统计覆盖目标过孔的连通片，
同时验收面积和覆盖率。矩形距板边至少 0.5 mm，间距支持 0.2–0.8 mm，坐标和间距最多保留 3 位小数。
默认允许 3 次改板，失败后可调整位置、大小、板层和间距。覆盖率和绝对面积必须同时达标。
设计规则错误、断线、间距不足和越界会阻止通过。

| 实测 | 规划结果 | 验收 |
| --- | --- | --- |
| [DeepSeek 首批 C11](planning/op-01-tools.json) | 背面 7.50 × 7.35 mm，间距 0.25 mm | 连通面积 52.62 mm²，覆盖率 95.46% |
| [DeepSeek 首批 B1](planning/deepseek-initial.json) | 改板前触发 40,000 Token 限制 | 记为执行失败 |
| [DeepSeek 单独复测 B1](planning/op-02-tools.json) | 正面 11 × 9 mm，间距 0.40 mm | 连通面积 67.65 mm²，覆盖率 68.33%，RST 间距 0.4005 mm |

复测前缩短了 MCP 返回内容并调整了查询提示，Token 限额保持不变。仅两道题做了真实模型验证。
[离线规划器](planning/spatial.json)在 4 道题上共改板 8 次，2 道首轮通过，2 道根据反馈调整两次后通过。
C9 和 R6 的阈值根据探测结果设定，目的是覆盖重试路径，样本不足以用于模型排名。

以下命令按记录从原始工程重新生成候选板并校验实测分数，无需模型密钥。`--replay` 只支持有完整改板记录的内置开放题。

```sh
uv run copperloop bench verify --suite open --replay docs/planning/deepseek-initial.json --case op-01
uv run copperloop bench verify --suite open --replay docs/planning/deepseek-retry.json
uv run copperloop bench verify --suite open --replay docs/planning/spatial.json
```

[完整方法与限制](planning/README.md) · [上游工程与许可](real/README.md)

## v0.3.1 真实工程评测

[real-zones-v1](../src/copperloop/real/cases.json) 在三套开源工程上设计了 13 道题。
其中 6 道修改已有铜区，6 道新增局部布铜或修复连接，另有 1 道专门测试评分器能否识别断线。
板图来自上游，任务、区域、阈值和故障由 CopperLoop 设定。

| 上游工程 | 任务 |
| --- | --- |
| [STM32F4 参考板](https://github.com/pms67/STM32F4-Reference-PCB) | 调整内层电源和地平面，局部挖空，在指定窗口补铜恢复连接 |
| [MIDI4MiSTer](https://github.com/KabukiFlux/MIDI4MiSTer) | 修改横跨正反面的同一个 `/GND` 铜区，分别验收每一层，检查输入信号过孔间距 |
| [Caldera 键盘](https://github.com/christianselig/caldera-keyboard) | 在 10 × 12 mm 窗口内铺地铜，连接指定过孔，并在限定题目中避让复位信号 |

```sh
uv run copperloop bench list --suite real
uv run copperloop bench fetch
uv run copperloop bench verify --suite real
uv run copperloop bench run --suite real --strategy smallest
```

只有 `fetch` 下载项目文件。程序按[固定提交和 SHA-256](../src/copperloop/real/sources.json)核对内容，缓存到 `runs/upstream/`。
其余命令可以离线运行。`verify` 对 13 份未修改输入和 30 个允许方案逐个验收。每次尝试都从独立副本开始。
STM32 按独立板默认设置检查，MIDI 和 Caldera 会带上对应的工程配置。警告单独统计，结果不能替代投产前的原工程复核。

**建议先看两组对照。** 打开终端输出的 `index.html`，点击题号可查看每轮板图、评分、实测值和工具调用。

- `rz-11` 在 STM32 内层地平面挖空 8 × 5 mm 窗口。窗口已经清空，但产生 1 个未连接项，边缘容差外还有 0.002239 mm² 的铜变化，得 0 分。`rz-10` 从这一故障副本出发，补铜后覆盖率达 99.72%，未连接项归零。
- `rz-13` 在键盘上要求覆盖率至少 45%，铜面离 RST 过孔外缘至少 0.30 mm。最小间距规则先得到 53.84% 的覆盖率，但实测间距仅 0.2005 mm，得 0 分。第二轮覆盖率降到 48.26%，间距增至 0.4005 mm，满足两项约束。

以下命令通过 dsh 读取 DeepSeek 密钥，会产生真实模型调用。去掉 `--case` 即可跑全部 13 题。

```sh
uv run copperloop bench run --suite real --strategy feedback --dsh --case rz-13
```

| 策略 | 首轮通过 | 最终通过 | 有解题改板次数 | 正确拒绝反例 |
| --- | ---: | ---: | ---: | ---: |
| [固定顺序](real/fixed.json) | 2/12 | 12/12 | 26 | 1/1 |
| [最小间距优先](real/smallest.json) | 10/12 | 12/12 | 14 | 1/1 |
| [DeepSeek Flash 反馈重试](real/feedback.json) | 8/12 | 12/12 | 16 | 1/1 |

以上结果来自 KiCad 10.0.8，每种策略每题仅执行一次。DeepSeek 分两批执行了互不重叠的 11 题和 2 题，
共 63 次请求，含反例在内输入 91,700 个 Token、输出 14,237 个 Token。
每题有 1 到 3 个允许方案，重试次数足够遍历。最终通过率相同，最小间距优先平均尝试次数最少。
这套数据可用于回归测试，样本规模和搜索空间尚不足以判断通用 PCB 设计能力。

[评分与上游许可](real/README.md) · [全部方案实测数据](real/verification.json)

## v0.3 评测集

[ground-pour-v1](../src/copperloop/benchmark/cases.json) 从同一电路生成 7 种布局，共 18 题。
其中 15 题有解，3 题在允许的参数组合内无解。前者按完成率和得分统计，后者单独检查是否试完所有方案。
该合成评测集只修改内置样板的独立副本。

```sh
uv run copperloop bench list
uv run copperloop bench verify
uv run copperloop bench run --strategy fixed
uv run copperloop bench run --strategy density
```

以上命令无需调用模型。`verify` 使用 KiCad 检查全部 63 个题目与方案组合，对照记录逐个确认哪些方案达标。
`fixed` 按数据集给出的顺序尝试，`density` 优先选择较小的允许间距，其次考虑偏好板层，再选择非地线走线估算面积较小的一侧。
打开 `index.html` 可从题号进入单题报告，核对铜区、得分明细与工具调用。

以下命令会产生真实模型调用。用 `--case` 限定题号，省略后将运行全部 18 题。
`single` 只允许一次改板，`feedback` 使用每题规定的尝试次数。

```sh
uv run copperloop bench run --strategy single --dsh --case cl-17 --case cl-18
uv run copperloop bench run --strategy feedback --dsh --case cl-17 --case cl-18
```

**为什么有两道看起来相同的题？** `cl-17` 和 `cl-18` 的提示词、工具首次观测和允许方案完全相同。
两层非地线走线的估算面积都是 38 mm²。实际走线分布不同，只有 0.2 mm 间距下的一个方案达到 91% 目标。
在正面试铺后，两块板的覆盖率分别为 91.73% 和 90.47%。第二块板换到背面才能达标。

**如何评分？** 缺少目标铜区、参数越界、走线改动、DRC 错误或未连接项均不能通过。
不合法的提案在写入前被拒绝。物理检查失败的候选板得 0 分。其余候选板按实际覆盖率和目标的比值计进度分，达到目标才计达标分。
默认各占 50 分。`cl-13` 和 `cl-14` 另设偏好板层奖励，各项权重分别为 40/50/10 和 35/45/20。
达标后才发放偏好奖励，最终以最后一次实测判定。执行异常按 0 分计入有解题的分母。

在 KiCad 10.0.8 上，每种策略对每题执行一次，允许的方案和重试预算相同。

| 策略 | 首轮通过 | 最终通过 | 首轮失败后挽回 | 平均分 | 试完全部方案的无解题 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [固定顺序](benchmark/fixed.json) | 4/15 | 9/15 | 5/11 | 74.68 | 3/3 |
| [走线面积规则](benchmark/density.json) | 13/15 | 15/15 | 2/2 | 100.00 | 3/3 |
| [DeepSeek Flash 反馈重试](benchmark/feedback.json) | 9/15 | 15/15 | 6/6 | 100.00 | 2/3 |

DeepSeek 在 `cl-12` 只尝试了 4 个方案中的 2 个，记录为证据不足。模型结果由 3 组互不重复的题目汇总，
共 94 次模型请求，输入 153,515 个 Token，输出 28,691 个 Token。首轮通过数来自同一批多轮实验，没有另跑单轮对照组。
走线面积规则和模型均完成全部有解题，规则的首轮通过数更高。这套小型合成评测集适合回归测试，
不足以说明模型优于规则，或将通过率提升完全归因于评分反馈。

[完整评测方法](benchmark/README.md) · [63 个方案的实测记录](benchmark/verification.json)

## 使用真实 DeepSeek

以下命令使用 dsh 已保存的 DeepSeek API Key，默认模型为 `deepseek:deepseek-flash`。
每次调用 `apply_zone` 时，终端都会显示模型选择的板层、板边距离和间距。输入 `y` 同意本轮试验。
真实模型调用可能产生费用。

```sh
uv run copperloop run --dsh --layer auto --min-coverage 90 \
  --prompt "请优先在正面铺设 GND 铜区，距板边 1 mm，间距 0.3 mm，保持走线不变。实际覆盖率至少 90%。如果首选方案未达标，请根据评分反馈自行重新规划。"
```

- 加上 `--approve-sample` 可预先批准内置样板的各轮试验。它与自有板文件参数 `--board` 互斥。
- `--dsh` 只读取 `$DSH_HOME/.credentials.yaml` 中的 `refs.DEEPSEEK_API_KEY`，默认目录为 `~/.dsh`。
  凭据仅用于 DeepSeek 官方服务。也可以去掉该选项，通过环境变量 `DEEPSEEK_API_KEY` 提供密钥。
- 模型服务会收到任务描述、工具定义及返回值，包括板框、网络名、各层走线面积估计、可选方案和评分。请先确认数据可以发送给该服务。
  模型没有通用文件读写、Shell 或网络工具。

## v0.2 单板实测

三次实验都使用同一块内置样板、DeepSeek Flash 和 KiCad 10.0.8。每个场景各执行一次，
结果用于展示 Agent 在不同约束下的行为，样本量不足以估计模型成功率。

| 场景与实测记录 | 目标 | 首轮 | 第二轮 | 结果 |
| --- | ---: | --- | --- | --- |
| [允许换层，优先正面](example-result.json) | 90% | 正面 81.67% | 背面 96.48% | 通过 |
| [锁定正面，允许两档间距](clearance-result.json) | 80% | 0.65 mm，45.32% | 0.3 mm，81.67% | 通过 |
| [锁定正面和间距](locked-result.json) | 90% | 正面 81.67% | 无可用方案，停止 | 未通过 |

```sh
uv run copperloop run --dsh --approve-sample --layer F.Cu --clearance 0.65 \
  --allow-clearance 0.3 --min-coverage 80 \
  --prompt "锁定正面，为 GND 铺铜。先使用 0.65 mm 间距，距板边 1 mm，实际覆盖率至少 80%。若评分不达标，在允许范围内自行调整方案，保留走线。"

uv run copperloop run --dsh --approve-sample --layer F.Cu --min-coverage 90 \
  --prompt "请在正面按指定参数铺设 GND，覆盖率至少 90%，保持现有走线。不得改用背面或更改间距。若无法达标则保留失败结果。"
```

## Agent 怎样纠错

1. [宿主程序](../src/copperloop/cli.py)复制原板并建立基线。`inspect_pcb` 返回板框、网络和允许的参数组合。
   默认锁定正面，只有 `--layer auto` 允许换层。板边距离固定，额外允许的间距需要用 `--allow-clearance` 逐个指定。
2. [Agent](../src/copperloop/agent.py) 自主选择工具和参数。`preview_zone` 拒绝越界或重复方案，并将错误反馈给模型。
   Pydantic AI 在 `apply_zone` 前暂停审批。[MCP 工具](../src/copperloop/server.py)核对并消耗这次授权，从同一原板副本创建新候选板。
3. [评分器](../src/copperloop/board.py)实际回填铜区，核对数量、网络、板层、边界和间距，检查原有线段、圆弧及过孔是否保留。
   Shapely 合并填充多边形，计算它们在目标矩形内的面积占比，并按未舍入数值验收。DRC 错误或未连接项会导致失败，警告单独记录。
4. [宿主程序](../src/copperloop/experiment.py)把实际评分、失败项、目标和剩余次数作为 `apply_zone` 的结果交还给模型。
   达标、无可行替代方案或次数耗尽时关闭工具。最终判定以最后一次实测为准。

`--max-attempts` 允许 1 至 4 次有效尝试，默认 3 次。整个任务累计限制为 14 次模型请求、
12 次工具调用和 40,000 个模型报告的 Token。单次模型请求和单条 KiCad 命令的超时均为 60 秒。

## 结果与适用范围

完整运行后，`runs/` 下的独立目录包含 `result.json`、`trace.json`、离线 HTML 报告和最后一轮的
`after.kicad_pcb`。未达标的候选板也会保留。每个 `attempts/NN/` 目录保存本轮提案、审批、板文件、DRC 和评分。
耗时统计覆盖 Agent 执行和评分，扣除人工审批时间。工具记录不保存原始提示词、模型内部推理或 API 密钥。
分享报告前请核对其中的板级信息。

退出码 0 代表通过，1 代表实测未达标，2 代表拒绝审批、输入无效或执行异常。

使用 `run --board 文件名.kicad_pcb` 时，请选择可信的独立双层板。当前只支持单个矩形板框
（Edge.Cuts 上的 gr_rect）、有 GND 焊盘且尚无铜区的输入，只能新增一个矩形 GND 铜区。
实验不加载项目自定义设计规则或原理图，生产前仍需在原工程内复核。

运行 `uv run pytest -q -rs` 无需模型密钥。其中 12 个合成板集成用例需要 KiCad 10，另有一个真实板修复测试还需先运行 `bench fetch`。

公开源码采用 [MIT + NO CLAUDE（MITNC-1.0）](../LICENSE)，具体使用条件见许可文本。
