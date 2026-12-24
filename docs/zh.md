# CopperLoop · KiCad 布铜助手

一块没铺地铜的 PCB 也可能通过设计规则检查（DRC）。如果用户要求 Agent 布铜，只看 DRC 就有可能把“什么都没做”判成成功。

这个实验让 Agent 在工程副本上执行一次修改，再用独立评分器读取 KiCad 回填后的几何数据，分别检查任务完成情况和设计规则。[English](../README.md) · [评测结果 JSON](example-result.json)

![KiCad 改板前后对照与评分](report.png)

## 快速运行

准备 Python 3.11 及以上版本、[uv](https://docs.astral.sh/uv/) 和 [KiCad 10](https://www.kicad.org/download/)。请确认终端可以运行 `kicad-cli version`，输出版本号为 10.x。

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run copperloop demo
```

打开终端输出的 `report.html`，对比两块板并展开工具调用记录。安装依赖后，演示可离线运行。演示通过 Pydantic AI 的 FunctionModel 重放工具调用，只对内置示例板自动审批。MCP 通信、文件修改、KiCad 回填、DRC、绘图及评分均实际执行。

## 用一个反例验证评分器

内置的 48 × 30 mm 双层板有 6 条已连接的网络和 12 个通孔焊盘。目标是在指定铜层铺设 GND 铜区，默认距板边 1 mm、间距 0.3 mm。评分器计算目标矩形内实际填充多边形的并集面积占比。80% 是本例的任务要求。

| 试验 | 目标区域覆盖率 | DRC 错误 | 任务判定 |
| --- | ---: | ---: | --- |
| 原板 | 0.00% | 0 | 失败 |
| 正面，默认参数 | 81.67% | 0 | 通过 |
| 背面，`demo --layer B.Cu` | 96.48% | 0 | 通过 |
| 正面，`demo --clearance 0.65` | 45.32% | 0 | 失败 |

以上数据来自 KiCad 10.0.8 的本地运行，衡量的是铜区覆盖率。扩大间距后，可铺铜的面积减少，最后一项会返回退出码 1。

## 接入支持工具调用的模型

先启动本地模型服务，将命令里的 `YOUR_MODEL` 换成已经安装的模型名称。命令行参数单独定义验收条件。即使模型选错了板层，程序也会在写入前发现差异。

```sh
export OLLAMA_BASE_URL=http://127.0.0.1:11434/v1
uv run copperloop run --model ollama:YOUR_MODEL \
  --layer B.Cu --inset 1 --clearance 0.3 \
  --prompt "在板子背面铺地铜，离板边 1 毫米，间距 0.3 毫米。"
```

1. Agent 通过 stdio MCP 调用 `inspect_pcb` 和 `preview_zone` 获取板框、网络与拟修改范围。
2. 调用 `apply_zone` 时，Pydantic AI 暂停执行。宿主程序核对参数并请求人工审批，拒绝后不生成候选板。
3. 审批通过后，工具在独立目录写入副本。KiCad 重填铜区，评分器校验目标层、网络、边界、间距、实际覆盖率和 DRC。未连接项和 DRC 错误会导致失败，警告单独报告。
4. 每次完整运行会在 `runs/` 下保留独立的 PCB、SVG、JSON 结果和离线 HTML 报告。退出码 0 代表通过，1 代表未达标，2 代表输入或执行异常、审批被拒。

自动测试使用本地模拟接口验证模型协议，尚未评估真实模型的任务成功率。模型可读取提示词、网络名和板框信息，请根据数据权限选择服务。

## 支持范围

使用 `run --board 文件名.kicad_pcb` 可指定独立的双层示例板。当前只支持单个矩形板框（Edge.Cuts 上的 gr_rect）、有 GND 焊盘且尚无铜区的输入。只复制 PCB 文件，不载入项目级自定义设计规则或原理图。输出用于实验，仍需在原工程中完成正式设计检查。

运行 `uv run pytest -q -rs` 检查工具调用、审批和评分行为。未安装 KiCad 10 时会跳过三项真实改板测试。

公开源码采用 [MIT + NO CLAUDE（MITNC-1.0）](../LICENSE)，具体使用条件见许可文本。
