# CopperLoop · 会根据实测结果重新规划的布铜 Agent

在一块双层 PCB 上，用户要求铺设 GND 铜区，覆盖率至少 90%，并保留原有走线。
DeepSeek 首先选择正面。KiCad 设计规则检查（DRC）通过，但实际覆盖率只有 **81.67%**。
评分器把这项失败和测量值返回给模型。模型随后选择背面，在一份新副本上达到 **96.48%**。

[English](../README.md) · [v0.3 评测集](#v03-评测集) · [完整工具调用记录](example-trace.json) · [逐轮评分与用量](example-result.json)

![原板、首次未达标的正面布铜和通过五项检查的背面布铜](report.png)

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

## v0.3 评测集

[ground-pour-v1](../src/copperloop/benchmark/cases.json) 从同一电路生成 7 种布局，共 18 题。
其中 15 题有解，3 题在允许的参数组合内无解。前者按完成率和得分统计，后者单独检查是否试完所有方案。
所有评测只会修改内置样板的独立副本。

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

运行 `uv run pytest -q -rs` 无需模型密钥。未安装 KiCad 10 时会跳过 12 个真实改板用例。

公开源码采用 [MIT + NO CLAUDE（MITNC-1.0）](../LICENSE)，具体使用条件见许可文本。
