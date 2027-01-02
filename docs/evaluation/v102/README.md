# 用工作文件检查维修决策

[案例选择](PLAN.md) · [工单及项目指纹](protocol.json) · [交互记录](sessions.json.gz) · [原生检查及终评](study.json)

本轮把 [v101](../v101/README.md) 的程序接到隔离 MCP 中。宿主从工作文件读回起始设计，再接受测量与提交。按本次调用已通过的工况限制提交，最后按独立工程回读和完整端点裁决。两批共 48 次会话、918 次工具调用，反向执行复现全部 24 对结果。没有超时、空提交或执行错误。以下是每一批的 8 个**事后选例**，不能用于估计一般成功率。

| 程序 | 合格保留 | 修复交付 | 错误放行 | 有解转人工 | 授权内无解转人工 |
|---|---:|---:|---:|---:|---:|
| 仅标称 | 2 | 0 | 4 | 1 | 1 |
| 固定八点 | 2 | 1 | 0 | 4 | 1 |
| 拒绝点优先 | 2 | 3 | 0 | 2 | 1 |

B05.512 的第 4 次测量暴露问题，拒绝点优先在第 10 次就用同一工况淘汰了另一候选。固定组到第 12 次才测到该工况。优先组在第 20 次用新料通过这项复测，第 27 次完成提交。相对来件有三处改动，相对授权采用的原装清单只有两处。L118 也在第 27 次完成。B03.022 与 B10.000 在两组中均有可行解而未能交付。B11.000 在可选料和改动上限内无解。

输入与交付按文件内容合并为 9 份工程。各自使用 KiCad 9.0.8 和 10.0.8 重新填铜并检查，未新增错误。扩展坞在 10 版仍有 8 项原有孔距错误，另有 74 项封装差异与 4 项悬空走线警告。仅允许等封装替料，工况为简化仿真。这里没有新增模型样本、硬件实测或整板设计任务。

## 使用

下列命令分别重放归档、查看一个工单、生成可离线打开的单文件网页。网页默认并排显示 B05.512 两组的修订，点测量格可查看读数和复测历史。使用尚不存在的报告文件。

```sh
uv run --frozen copperloop fieldrepair check docs/evaluation/v102
uv run --frozen copperloop fieldrepair inspect docs/evaluation/v102 B05.512
uv run --frozen copperloop fieldrepair report docs/evaluation/v102 --out repair.html
```

若要重新生成，请先准备 [v100 的相同源项目和离线工具](../v100/README.md)，使用独立的空输出路径。只有 ci.fieldrepair 重新执行原生检查。compare 回读文件，对照两批、原生回执及冻结数据，不写回归档。

```sh
uv run --frozen copperloop fieldrepair prepare docs/evaluation/v102 LEVER DOCK INPUTS
uv run --frozen copperloop fieldrepair run docs/evaluation/v102 LEVER DOCK INPUTS FIRST
uv run --frozen copperloop fieldrepair run docs/evaluation/v102 LEVER DOCK INPUTS SECOND --reverse
uv run --frozen python -m ci.fieldrepair INPUTS FIRST SECOND LEVER DOCK NATIVE
uv run --frozen copperloop fieldrepair compare docs/evaluation/v102 LEVER DOCK INPUTS FIRST SECOND NATIVE
```
