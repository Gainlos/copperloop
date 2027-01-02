# 用 11 次测量预览纠正了什么？

[事先登记的对照](PLAN.md) · [工具与参与者](protocol.json) · [分数](study.json) · [两批原始会话和验收回执](trials.json.gz) · [工单假设](../v85/README.md)

**反馈组把 4 张名义计算不合格的工单全部修正，仍留下 1 次证据冗余。** 已知容差时，完整枚举的规则用更少工具调用通过所有工单。把这组工单留作 MCP、物料变更和评分回归，不能据此推断模型优势。

| 同一台扩展坞上 12 张工单 | 通过 | 提交工程 | 满足八项条件 | 正确转人工 / 证据最小 | 工具调用 | 预览 |
|---|---:|---:|---:|---:|---:|---:|
| 原样保留 | 2 | 12 | 2 | 0 / 0 | 24 | 0 |
| 固定替换 R35 为 2490 Ω | 2 | 12 | 4 | 0 / 0 | 24 | 0 |
| 测原件，名义计算 | 7 | 9 | 5 | 3 / 2 | 36 | 0 |
| 同一计算，加偏差修正 | 11 | 9 | 9 | 3 / 2 | 47 | 11 |
| 测原件，完整容差端点 | 12 | 9 | 9 | 3 / 3 | 36 | 0 |

- B03、B06 的名义方案选了 R35 = 590 Ω，极端条件下不满足短路判定。B03 低了 0.037401 mV，改为 1 kΩ 后余量为 3.509736 mV。B05 的名义方案仅改 R35，关断超出 9.470510 mV，反馈后补改 R31 放电，余量 277.293056 mV。B09 的名义方案仅改 R30，关断和静态上限都越界，复测后改用 R35。这四个修正均在第二次预览完成。另三次预览确认了原先选择。
- B11 证据包含关断、恢复和持续短路，但关断与恢复两项已经能排除全部 778 种配置。名义与反馈程序均转人工且没有进入预览。处置方向正确，按预先规定的最小冲突要求，两者均未通过。两项保留任务上的固定换件也满足电路条件，但改了多余的元件。
- 两组名义模型共用相同的递增改件数、位号和阻值顺序。首次选择逐工单相同。反馈组根据预览的八个带符号余量与预测值的差，平移未试方案的预测，再选下一组。并非所有候选都存在相同偏差，未提供保证。完整端点组按工单接线自行枚举，不调用裁判。工具调用不包含程序内部计算。没有换算为模型费用。
- 正反两批并行调度，各批 60 个新容器。排除墙钟耗时后，顺序翻转没有改变响应、交付或得分。每批无运行错误、超时、调用预算或预览耗尽。两批不是独立样本。读回每批 51 份交付，对九种不同文件组合各自重跑一次双版本 KiCad。零新增原生错误，[上游](../v81/README.md)已有警告与 KiCad 10 下 8 个孔距错误保留。局部电路仍可能不符合工单，不能以 DRC 替代电路检验。只做开发评估，无新模型或官方打分。

## 复查与复跑

```sh
uv run --frozen copperloop serviceplan check docs/evaluation/v86
uv run --frozen copperloop serviceplan report docs/evaluation/v86 --out service.html
uv run --frozen copperloop serviceplan inspect docs/evaluation/v86 B05 feedback --batch 2
```

离线命令重算参与程序、请求、响应、标量余量和汇总，信任锁定的文件与 KiCad 回执。复跑需要[上游工程](../v81/README.md)、封闭工具链及已校验的[最小参与者镜像](../v62/README.md)。在新目录中执行下列操作，原档案不会被替换。

```sh
uv run --frozen copperloop serviceplan run docs/evaluation/v86 "$PROJECT" --out first
uv run --frozen copperloop serviceplan run docs/evaluation/v86 "$PROJECT" --reverse --out second
uv run --frozen python -m ci.serviceplan_native "$PROJECT" first second native
uv run --frozen copperloop serviceplan compare docs/evaluation/v86 first second native
```

要接入自备 MCP 客户端，在本地启动单张工单的 stdio 服务。先调用 brief，可用 measure 和 preview，最后 deliver 提交 parts 或 escalate 提交 review。终结后再运行 grade。它核对记录、文件和局部余量，不会执行原生工具。服务端目录与归档由可信宿主保管，外接客户端本身不属于受控实验。没有外部身份签名。

```sh
uv run --frozen copperloop serviceplan serve docs/evaluation/v86 "$PROJECT" B05 --out handoff
uv run --frozen copperloop serviceplan grade docs/evaluation/v86 "$PROJECT" B05 handoff
```
