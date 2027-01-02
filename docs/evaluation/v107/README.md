# 从缺料清单到可检查的实际工程

[固定工单](PLAN.md) · [离线容器和客户端](protocol.json) · [MCP 轨迹](sessions.json.gz) · [原生回执](study.json) · [前序库存分析](../v106/README.md)

**在前八张工单中，两种允许改接的程序都交付了八份合格工程，固定接法的强程序各完成五张。** 其中三张必须改接，最后一张 106741 至少需要变更两个端子。两批共 80 次离线容器会话，1,314 次工具请求，62 份保存文件集，18 次转人工。逆序重复确认 40 对完整交互与交付一致。无超时、调用错误或工程生成错误。

| 每批 8 张 | 合格 | 误放 | 转人工 |
|---|---:|---:|---:|
| 目录顺序，仅标称 | 3 | 2 | 3 |
| 固定接法，八点 | 5 | 0 | 3 |
| 允许改接，八点 | 8 | 0 | 0 |
| 固定接法，十二点 | 5 | 0 | 3 |
| 允许改接，十二点 | 8 | 0 | 0 |

- 106741 的八点程序在第九次测量后提交。R4.1 接 HIGH、R6.1 接 V12、R7.2 保持接地。R1、R4、R6 分别选用 11.5、22、82 kΩ。原理图与 PCB 回读确认两个端子变化，铜线长 231.125 mm，有 14 个过孔。独立验收的七项识别余量最小值为 115.851 mV。
- 134578 与 30079 的目录顺序方案都在标称状态通过，实际保存工程的松开识别余量均为 −246.103 mV。换件选择不同但漏掉同一项要求。估算和判定仅针对 [v104 的静态模型](../v104/README.md)。
- 62 次交付按六个文件的摘要合并为 12 份独立文件集。每份都重新执行两版 KiCad 的填铜、DRC、ERC、图板一致性、XML 及生产文件导出。KiCad 9.0.8 和 10.0.8 均无错误或开路，10 版每份仍有 13 条封装库差异警告。核对的是实际项目、原生输出与工具请求的绑定。运行时长覆盖客户端和会话准备，工程生成和原生复验另行执行。

参与程序只能读取工具协议和本次工单，宿主按其提交的端子及阻值生成文件。重复次数用于检查可重复性。这些工单来自同一公开开发夹具，尚无跨产品的成功率证据，也没有模型推理或实物试验。[上游与署名](../v88/README.md)。

## 操作

check 读取存档、重演客户端、核对传输及工程回执。inspect 返回两个批次的一单轨迹。离线核对不会重启容器。

```sh
uv run --frozen copperloop netdelivery check docs/evaluation/v107
uv run --frozen copperloop netdelivery inspect docs/evaluation/v107 106741 free8
```

按 [v105](../v105/README.md) 准备 SOURCE 和 KiCad 映像，以及协议绑定的本地 Python 运行环境。新建互不重叠的输出目录。ci.netdelivery 调用独立原生工具。compare 重新读回每份文件，比较决策、工程和原生结果，不要求耗时逐毫秒相等。

```sh
uv run --frozen copperloop netdelivery run docs/evaluation/v107 SOURCE FIRST
uv run --frozen copperloop netdelivery run docs/evaluation/v107 SOURCE SECOND --reverse
uv run --frozen python -m ci.netdelivery SOURCE FIRST SECOND NATIVE
uv run --frozen copperloop netdelivery compare docs/evaluation/v107 SOURCE FIRST SECOND NATIVE
```
