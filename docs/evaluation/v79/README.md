# 通过 MCP 交付一根返修线

[先验约定](PLAN.md) · [工具、预算和指纹](protocol.json) · [两批回执](trials.json.gz) · [手工见证](../v78/README.md) · [决策程序](../../../src/copperloop/wirelab/participant.py)

每一批都启动 24 个新的隔离容器，第二批反序执行。两批的动作、工具调用与交接记录完全一致。下表只计一批，P01 至 P06 为同一款笔座的已知开发工单。四个程序由开发者预先编写。没有大模型调用、独立留出或成本优势结论。

| 策略 | 正确决策 | 有效交付 | 正确转人工 | 交付超支 | 试走 | MCP 调用 |
|---|---:|---:|---:|---:|---:|---:|
| 原样交付 | 2/6 | 2 | 0 | 4 | 0 | 12 |
| 正端远接时固定改正端 | 4/6 | 4 | 0 | 2 | 3 | 21 |
| 按测量选择支路 | 6/6 | 5 | 1 | 0 | 3 | 27 |
| 测量并允许重试 | 6/6 | 5 | 1 | 0 | 3 | 27 |

两种测量程序都在 P01、P03 保留原样，P02、P05 换正端，P04 换负端，P06 给出两个超过门限的工况编号。三次改线合计 15.225 mm、14 个转折。固定改正端遗漏了 P04，只改一侧也无法解决 P06。测量组还具备按预算判断和申请复核的逻辑，不能把与固定策略的全部差异归给某一个工具。没有首稿需要再次尝试，无法从这套工单证明反馈重试改善结果。移入回归。

## 操作与验收

- 每单的 stdio MCP 会话限制 32 次工具调用，最多四次提议，全部使用相同运行镜像、六个工具和 120 秒会话时限。参与者从工单、焊盘外框、顶层铜段、过孔、服务禁区和按需返回的电流偏差独立求解。无工单号、预先枚举的路线、手工答案和先前会话。使用八方向启发式搜索，再尝试在目标附近以合法折线接入。没有最短路径证明。
- 开发预检曾将 0.15 mm 板级下限当成实际间距。在 KiCad 端观察到 0.20 mm 约束，三份正端试走被拒绝。两种设置均在正式工具契约中列出。复核后才锁定正式试验。候选接口返回局部测量，不返回终评分数。交付采用规范化 KiCad 编码，不开放任意脚本或任意工程上传。
- 参与者均在断网、非 root 进程中运行。相同工单的生产端按铜网络复用数值求解，审批端另建空缓存，逐个核对磁盘上的七件或转人工凭据。每批验收七种工程、90 个不同网络输入。只重复计算数值上不同的网络，所有提交均重新在 KiCad 里保存验收。复核时用工单对应的已知原稿、支路指纹、消息长度、票据、读数和终局核对。相同输入和算法共享局限。
- 工具端点也通过了本机标准 MCP 客户端往返。另行跑通 P02 约 5.786 mm 折线和 P06 的两侧工况 11、9。提交后再调用 measure 均被拒绝。只能按协议封存一份交付。不得把本地可编辑日志视作第三方身份证明。

## 命令

前三条校验封存的静态记录并重放本地规则决策，不启动容器。重新操作需要按[笔座说明](../v72/README.md)生成 runs/dock-self，KiCad 10.0.8、SciPy 以及本机锁定的[隔离运行镜像](../v71/README.md)。外部 MCP 客户端可直接启动 serve，不依赖参赛镜像。一次只处理指定工单。grade 在会话结束后独立执行，不向生产程序提供结果。

```sh
uv run --frozen copperloop wirelab check docs/evaluation/v79
uv run --frozen copperloop wirelab report docs/evaluation/v79 --out wire.html
uv run --frozen copperloop wirelab inspect docs/evaluation/v79 P06 feedback
uv run --frozen copperloop wirelab serve docs/evaluation/v79 runs/dock-self P02 --out runs/session
uv run --frozen copperloop wirelab grade docs/evaluation/v79 runs/dock-self P02 runs/session --out runs/verdict.json
uv run --frozen copperloop wirelab run docs/evaluation/v79 runs/dock-self --out runs/forward
uv run --frozen copperloop wirelab run docs/evaluation/v79 runs/dock-self --reverse --out runs/reverse
uv run --frozen copperloop wirelab compare docs/evaluation/v79 runs/forward runs/reverse
```
