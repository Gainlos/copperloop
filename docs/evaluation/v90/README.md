# 同一套搜索程序，换一款电路还管用吗？

[迁移计划](../TRANSFER.md) · [预定口径](PLAN.md) · [冻结前后的同一参与者](protocol.json) · [按难度汇总](study.json) · [逐次测量与工程凭证](records.json.gz)

**拿走电路方程和物料标签后，四种程序仍能在新接口上执行。** 线性估计在 512 个起点获得 347 个最少改件方案。邻近搜索有 241 个。合格方案由工程人员设计的[低压手柄子板](../v89/README.md)、受控目录和静态窗口模型定义。两款产品都需要人先给出拓扑和仪器。这是局部决策程序迁移，未经模型、整机或安全评估。

## 相同 16 次预览预算

| 方法 | 最少改件 | 满足功能条件 | 多换元件 | 无交付 | 预览数 |
|---|---:|---:|---:|---:|---:|
| 原件检查 | 27 | 27 | 0 | 485 | 0 |
| 固定顺序抽样 | 62 | 62 | 0 | 450 | 7270 |
| 邻近搜索 | 241 | 253 | 12 | 259 | 6472 |
| 线性估计 | 347 | 377 | 30 | 135 | 6409 |

| 最少改动 | 起点 | 原件 | 固定抽样 | 邻近 | 线性 |
|---|---:|---:|---:|---:|---:|
| 保留 | 27 | 27 | 27 | 27 | 27 |
| 一颗 | 174 | 0 | 35 | 134 | 147 |
| 两颗 | 251 | 0 | 0 | 78 | 137 |
| 三颗 | 60 | 0 | 0 | 2 | 36 |

- 邻近与线性共同完成 209 个最少改件目标。仅邻近完成 32 个，仅线性完成 138 个，均未完成 133 个。两组差距集中在需要联合修改时。在[扩展坞](../v87/README.md)两者都是 6/9。产品间任务结构、输入数和解密度都不同，不能简单合并为统一的成功率。
- 固定抽样在每单重新使用同一种子。62/512 描述该排列对当前目录的表现。跨工单的选择相关，不能当作独立的随机试验或一般抽样期望。该现象需要单独审计。
- 每个起点都是同一手柄子板的一个参数组合。每种组合由两套解析方法独立校准。[五份代表性选型](../v88/README.md)另有 ngspice 记录。用全部合格选型到起点的改件数确定最少需要换几颗。全部 27 个目标交付共做 54 次原生检查。KiCad 9 和 10 没有图板差异、开路、ERC 或 DRC 错误。10 版每份仍有 13 条库警告。没有为所有不合格起点生成 PCB。
- 宿主重跑 2,048 次相同策略，完整顺序和余量摘要一致。按难度各选三组不同起点，四个程序、两个方向，另起 96 个受限进程运行标准 MCP，逐次调用与本地结果一致。零超时、运行错误或顺序变化。原件检查不会用掉预览，其他组的未交付均用完预算。有限次搜索未找到不代表无解。
- L008 线性第 15 次、L064 邻近第 16 次都找到 R1、R4、R6 为 4930、43200、10700 Ω 的组合。两份从原生子工程按结果导出的文件与已经通过的目标完全一致。两次决策只涉及一种工程版本。

## 审阅与重跑

```sh
uv run --frozen copperloop crossmeter check docs/evaluation/v90
uv run --frozen copperloop crossmeter inspect docs/evaluation/v90 L008 linear
uv run --frozen copperloop crossmeter report docs/evaluation/v90 --out search.html
uv run --frozen copperloop crossmeter census docs/evaluation/v90
uv run --frozen copperloop crossmeter export docs/evaluation/v90 L064 walk "$VARIANT_3" --out selected
```

check 重做解析条件、最小距离、完整测量记录与两批 MCP 请求复查，信任已有 KiCad 回执。census 从零重跑全量决策。export 从[上一版第三个工程](../v89/README.md)还原到空目录。仅已交付项支持此操作。交互报告可切换 512 种起点、四种策略和各步余量。

在有[相同镜像和目录输入](../v89/README.md)的本机复跑，可执行以下步骤。前三行单独验证参与者，后三个分片各生成九个不同目标，并交给最后一行统一核查。

```sh
uv run --frozen copperloop crossmeter run docs/evaluation/v90 --out first
uv run --frozen copperloop crossmeter run docs/evaluation/v90 --reverse --out second
uv run --frozen copperloop crossmeter compare docs/evaluation/v90 first second
uv run --frozen python -m ci.crossmeter 0 native0
uv run --frozen python -m ci.crossmeter 1 native1
uv run --frozen python -m ci.crossmeter 2 native2
uv run --frozen copperloop crossmeter native docs/evaluation/v90 native0 native1 native2
```
