# CopperLoop · 用 KiCad 验证 PCB Agent 的交付结果

[English](../README.md) · [快速运行](#快速运行) · [接入自己的 Agent](#接入自己的-agent) · [复现实验](reproduction.zh.md) · [版本历史](../CHANGELOG.md) · [许可](../LICENSE)

**CopperLoop 是用 Python 开发的 PCB 设计 Agent 评测框架。** 它记录 Agent 如何测量、修改和交付电路，再从保存的原理图、PCB 和物料清单（BOM）独立核对工程要求。你可以回放每次工具调用，找出哪条要求没有满足，也可以检查最终交付与审批时的方案是否一致。

## v1.18.8 · 找到了所有故障，为什么还会选错电阻？

在手柄接口电路上，固定抽样找出了所有不合格设计，却高估了 L177 的最低识别余量。根据测量结果调整后续测点的程序选中了 L250。两套方案只改了三颗电阻，走线保持不变。

| 交付方案 | R1 / R4 / R6 | 选型时估算 | 独立复核 |
|---|---|---:|---:|
| L177 · 固定抽样 | 4.93 / 51 / 10.7 kΩ | 326.440 mV | 292.873 mV |
| L250 · 主动测量 | 6.04 / 82 / 11.5 kΩ | 294.237 mV | **294.237 mV** |

两份工程在 KiCad 9 和 10 下均无电气规则或设计规则错误。KiCad 10 每份有 13 条封装库差异警告。余量相差 **1.364262 mV**，来自限定工况的静态计算。本次比较使用预先编写的程序，没有新增模型调用或硬件实测。

[查看测量策略与选型反例](evaluation/v114/README.md) · [查看交付文件和原生检查记录](evaluation/v115/README.md)

## 快速运行

准备 Python 3.11 或更高版本和 [uv](https://docs.astral.sh/uv/)。首次安装依赖可能需要联网。安装完成后，以下复核与报告生成可离线运行，无需 KiCad 或模型密钥。

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run --frozen copperloop marginboard check docs/evaluation/v115
uv run --frozen copperloop reserveaudit report docs/evaluation/v113 preferences.html
```

第一条检查命令读取 L177 与 L250 的归档证据，输出中的 `gain_mv` 应为 `1.364262`。第二条命令生成库存工单查看页。用浏览器打开 **`preferences.html`**，输入工单 **629**，分别试试 50 mV 和 75 mV。

[![工单 629 的两个选型方案、识别余量、改线量和过孔变化](images/preferences.png)](evaluation/v113/README.md)

为什么目标调高后反而选了余量更低的方案？这张工单的库存最多只能达到 51.883 mV。目标设为 50 mV 时，程序选择能达标的方案，多改 94.226 mm 走线。设为 75 mV 时，没有方案达到偏好，程序退回改线最少的电气合格方案。若目标属于强制要求，应拒绝该回退。[查看逐档对照](evaluation/v112/README.md)

## 三项可复核的发现

| 评测问题 | 观察结果 | 适用范围 |
|---|---|---|
| [模型能否稳定交付](evaluation/v59/README.md) | 历史 96 次尝试中，59 次交付了完整文件，原评分有 49 次通过。在 80k 输出上限下，8 个模型与任务组合均至少通过一次，只有 3 个组合三次全过。 | 4 个模型、2 道共用载板的产品题。首轮和预算对照的时限不同。 |
| [自测能否拦住不合格设计](evaluation/v109/README.md) | 固定八点漏放 29 单。按电路响应选择测点后，172,467 种有解库存均交付合格方案，3,149 种无解库存均转人工。 | 175,616 种库存来自同一开发夹具。每单最多测量 28 次，改进策略利用了已知反例。 |
| [评分器能否分清仿真异常与设计失败](evaluation/v36/README.md) | 七份因 ngspice 警告提前退出的交付均满足独立复查的交流幅值要求。原成绩保持不变。 | 复查了 59 份模型交付和 12 份确定性对照，重复两遍。 |

[局部电路搜索](evaluation/v104/README.md)覆盖 12 种接法，每种接法有 512 种阻值组合。6,144 套候选电路中，268 套通过了全部静态要求。

[PCBA-Bench 公开题校准](evaluation/v63/README.md)单独统计。[笔座](evaluation/v75/README.md)得分 0.29，[八层扩展坞](evaluation/v82/README.md)得分 0.26，[VP-AUX 整板](evaluation/v98/README.md)两次均在验证阶段退出，未取得分数。这些交付由专用工程程序生成，不能用来给模型排名。

## Agent App 与 Agent Eval 如何协作

1. **执行与审批**　[宿主程序](../src/copperloop/cli.py)提供工单、工具和预算。[基于 Pydantic AI 的布铜 Agent](../src/copperloop/agent.py)根据 KiCad 的反馈修订方案。[维修任务](evaluation/v102/README.md)通过 MCP 记录测量和修订，[工程变更流程](evaluation/v37/README.md#从工单到审批的本地演示)支持对比、审批、拒绝和回滚。
2. **独立验收**　[文件读取器](../src/copperloop/netboard/recover.py)从保存的文件恢复器件和连接，核对设计并重新计算电气余量。[原生验证](../ci/marginaudit.py)还会实际执行 KiCad。检查项目随任务变化。
3. **复盘**　对照每次工具调用、未满足的要求和最终交付。报告区分没有交付、预算耗尽、运行异常和设计失败。

```sh
uv run --frozen copperloop fieldrepair report docs/evaluation/v102 --out repair.html
uv run --frozen copperloop evidence report docs/evaluation --out evidence.html
```

打开 `repair.html` 回放一次维修，或打开 `evidence.html` 查看历史模型实测。再次运行请换用新的输出文件名。生成报告会核对归档，重新执行 KiCad 则需按[工程复验说明](evaluation/v115/README.md)准备环境。归档校验通过只说明记录一致，仍可能包含失败或未完成的任务。

## 接入自己的 Agent

用[公开电路设计题 T00](evaluation/v33/README.md)导出工程包与提示词。在独立工作区中只向被测 Agent 提供工程包和任务说明，评分器与已知答案留在外部。

```sh
uv run --frozen copperloop blind dev --out runs/t00
uv run --frozen copperloop blind prompt runs/t00 > runs/prompt.txt
```

### 早期布铜示例

安装 [KiCad 10](https://www.kicad.org/download/)，确认命令行能找到 `kicad-cli`。下面的演示使用脚本 Agent 在内置样板上调用 MCP 工具，根据实测覆盖率和设计规则检查结果修改方案。

```sh
uv run --frozen copperloop demo --layer auto --min-coverage 90
```

### 使用真实 DeepSeek

[可选的在线运行示例](reproduction.zh.md#使用真实-deepseek)可能产生费用。仅使用允许外发的板图，密钥保留在仓库外。

### v0.3 评测集

[早期合成回归用例](benchmark/README.md)用于核对基础操作。当前 [1.x 兼容协议](evaluation/v1/CONTRACT.md)仅覆盖列出的 `eval` 命令和配对汇总格式。完整实验记录见[研究进展](evaluation/DEVELOPMENT.md)。

## 开发验证

```sh
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen pytest -q -rs
uv build --wheel
```

[持续集成](../.github/workflows/test.yml)检查安装包，并单独执行 KiCad 原生验证。代码采用 [MIT + NO CLAUDE (MITNC-1.0)](../LICENSE)，第三方材料沿用各自条款。
