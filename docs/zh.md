# CopperLoop · 会根据实测结果重新规划的布铜 Agent

在一块双层 PCB 上，用户要求铺设 GND 铜区，覆盖率至少 90%，并保留原有走线。
DeepSeek 首先选择正面。KiCad 设计规则检查（DRC）通过，但实际覆盖率只有 **81.67%**。
评分器把这项失败和测量值返回给模型。模型随后选择背面，在一份新副本上达到 **96.48%**。

[English](../README.md) · [完整工具调用记录](example-trace.json) · [逐轮评分与用量](example-result.json)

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
- 模型服务会收到任务描述、工具定义及返回值，包括板框、网络名、可选方案和评分。请先确认数据可以发送给该服务。
  模型没有通用文件读写、Shell 或网络工具。

## 三次真实调用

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

运行 `uv run pytest -q -rs` 无需模型密钥。未安装 KiCad 10 时会跳过 10 个真实改板用例。

公开源码采用 [MIT + NO CLAUDE（MITNC-1.0）](../LICENSE)，具体使用条件见许可文本。
