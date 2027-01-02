# v1.5.0 · 在真实开发板上新增 PWM 监测端口

**两种不同电路都满足了九组工况。** 另一个只在标称条件下自检的方案通过了 KiCad 检查，标称纹波 10.45 mVpp，却在四个工况中超过 12 mVpp。只对照某一份标准答案或只做标称点仿真，都会误判。

[参与者工单](BRIEF.md) · [开发资格与协议](PLAN.md) · [搜索基线](search.md) · [结果](summary.json) · [第一次](measurements.json) · [第二次](repeat.json) · [上游工程](https://github.com/sametgokmen/ppg-pulse-sensor/tree/10972f26e397df76ddcf0cfcb2ffcd6cd7496e81)

## 如何审阅

从仓库根目录运行以下命令。无需模型、工程下载、KiCad 或 Docker。第二条命令生成可独立打开的中文报告，逐项切换两种拓扑、搜索方案和不同故障。在“仅标称自检”中比较标称与最差工况。在“原功能退化”中检查原控制端的增益。图上只绘制新增对象，焊盘形状为示意。

```sh
uv run --frozen copperloop extend check docs/evaluation/v42
uv run --frozen copperloop extend report docs/evaluation/v42 --out runs/extension.html
```

本地复核检查归档指纹、工况定义、设计与 BOM 摘要、工况原始测量与阈值、求解预算、负对照失败原因和两轮一致性。它依赖归档中的 KiCad 记录。独立重做物理检查需要另行执行下方原生流程。

## 对照结果

所有交付来自同一个公开开发工程 SNS07。每轮 16 项，含两种可行性示例、十二份缺陷交付、一次仿真器缺失和一次独立搜索。使用相同镜像，两轮均重新生成文件、启动全新容器、重新检查原板及允许进入原生流程的交付。两份完整记录逐字节相同。两次重复只能验证复现性。此次没有模型调用。

| 方案 | 器件 | MON 最小增益 | 最慢 t95 | 最大纹波 | 最大短路电流 |
|---|---|---:|---:|---:|---:|
| 单级低通 | 47 kΩ、100 nF | 0.9470 | 17.084 ms | 11.081 mVpp | 0.07092 mA |
| 分压与滤波 | 39 kΩ、120 nF、470 kΩ | 0.8836 | 15.734 ms | 11.129 mVpp | 0.08547 mA |
| 限定搜索 | 82 kΩ、68 nF | 0.9161 | 20.165 ms | 9.340 mVpp | 0.04065 mA |

- 5 份交付在调用 KiCad 前被拒绝，分别为未改动、仅改旧电容、清单不符、修改项目设置和夹带旧板改动。
- 原生读回拦截 2 份，分别出现两个断点、一次短路及伴随的阻焊桥接。没有为它们赋电气分。
- 5 份过了图板检查却在电气上失败。除标称陷阱外，还有纹波过大、建立过慢、短路电流超限、原控制端增益降至 0.18976。过慢方案的部分稳态纹波未得到可靠测量，仍保留已测出的建立时间失败。
- 另将同一份合格交付在图板检查后移除仿真器访问。该结果为未决，未计作电路失败。
- 公开搜索仅覆盖单级低通及直排走线。它检查 17 个阻值域、12 组 RC 组合、19 个布局候选，48/256 个单位后即得到可行解。求解器只读取原板及公开要求，未获独立评分器反馈。这个基线已经通过，单题没有足够证据衡量复杂推理或泛化。

## 验收边界

工单允许自定一至五个无源元件、测试点、连接、位置和路径，约束为可审计的增量格式。主机将方案写为增量清单、原理图和 PCB，交付物保留原工程与许可。评分器先核对所有文件是否能从原件和申报变更严格重建。再用 KiCad 10.0.8 运行 ERC、网表导出、重新补铜并保存、DRC、图板一致性、新旧器件和走线校验。从导出的引脚和保存后的焊盘重建电气输入，经 ngspice 44.2 独立测量。

[上轮](../v41/README.md)的 58 项 ERC 和 37 项 DRC 警告仍保留在原档案。本轮以固定原件内嵌的符号和封装重建局部库，同一环境中原件与合格方案均无违规。没有关闭警告，库一致性只能说明与上游原件相符。未验证官方库或制造商资料。电气模型只涵盖指定的驱动、负载、无源支路及离散容差工况。没有覆盖整机、光路、医用场景、实物制造或采购。

## 导出与独立重测

首次获取源文件需要联网。仅获取固定提交的 SNS07 文件，已有缓存可省略 `--fetch`。上游工程不随本仓库分发。镜像须已在本机准备好，以下用 `copperloop-kicad` 代表本地 Linux amd64 镜像名。程序按镜像摘要运行独立的无网络、只读、非特权容器。每次使用全新输出路径。

```sh
uv run --frozen copperloop filter sources docs/evaluation/v41 --fetch
uv run --frozen copperloop extend solve docs/evaluation/v42 --out runs/choice
uv run --frozen copperloop extend export docs/evaluation/v42 runs/choice/design.json --out runs/delivery
uv run --frozen copperloop extend verify docs/evaluation/v42 runs/delivery --image copperloop-kicad --out runs/inspection
```

可把 `runs/choice/design.json` 换成按工单自写的 JSON 文件。验收命令返回 0 代表通过，1 代表交付失败，2 代表执行异常或未决。查看 `runs/inspection/grade.json` 获取分项依据。整套原生复验使用以下命令，第二次运行应独立完成。对比结果将重复一致性和与原档案的一致性分开列出。

```sh
for pass in 1 2; do
  uv run --frozen copperloop extend screen docs/evaluation/v42 --image copperloop-kicad --out "runs/extension-$pass"
done
uv run --frozen copperloop extend compare docs/evaluation/v42 runs/extension-1 runs/extension-2
```
