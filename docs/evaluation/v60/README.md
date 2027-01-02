# 双输入读口的 MCP 修订工作台

[服务和器件协议](BRIEF.md) · [开发试验设计](PLAN.md) · [逐项汇总](summary.json) · [首次运行](measurements.json) · [重复运行](repeat.json) · [独立物理与电气门槛](../v58/README.md)

**同样 9 份可行工单，保留首稿通过 3 份，按标称自测修订通过 5 份，按容差自测修订与整套重做均通过 9 份。** 按容差自测修订保留了原本合格的 3 份初稿。整套重做改变了其中 1 份。结果都来自同一个自建载板和确定性程序。

## 从一份失败的双版首稿开始

T06 两版必须共用电路与阈值，初稿 A8、B3。B 版采用额外 43 pF 的夹具，超过采样残差门槛。默认修订策略只移动 B 版到 2 号工位。打开 HTML 可对照初稿和终稿。以下命令在仓库根目录执行，输出不得已存在。

```sh
uv run --frozen copperloop monitor demo T06 --out proposed > proposed.json
pin=$(python3 -c 'import json; print(json.load(open("proposed.json"))["receipt"])')
uv run --frozen copperloop monitor inspect proposed --receipt "$pin"
uv run --frozen copperloop monitor review proposed --receipt "$pin" --out monitor.html
```

凭证放在工程目录以外。inspect 和 review 重演已接受操作，重新生成并核对每一个文件。旧凭证无法用于改动过的副本。拒绝的请求、同号重试和自由文本不保存。凭证依赖外部保留的摘要，不能证明调用方身份。

验收使用可信的本地 KiCad 10.0.8、ngspice 44.2 Linux 容器镜像。仅在全部文件与根据公开参数生成的受控文件相同时，才会启动独立容器。每个装配版本分别测量。原生失败、未决或缺少任一版都不能得到 complete。该命令没有批准或覆盖原件的功能。

```sh
uv run --frozen copperloop monitor verify proposed --receipt "$pin" --image "$NATIVE_IMAGE" --out review.json
```

## 接入自己的 MCP 客户端

将以下命令作为 stdio 进程启动。每次进程只处理一单，宿主指定输出目录。完成后从 monitor_finish 的回应保留 receipt。在此目录创建之前中断会丢失会话。提交时写入完整项目目录，转人工只保存凭证。工具不能指定文件路径、调用引擎或自行批准。

```sh
uv run --frozen copperloop monitor serve T06 --out my-proposal
```

| 工具 | 输入 | 行为 |
|---|---|---|
| monitor_brief | 空对象 | 返回工况、物料格点、位置负载、初稿、当前 head 和配额 |
| monitor_measure | head、request_id、assembly、scope | A 或 B，nominal 或 endpoints。检查七项电气要求与已填阈值，返回自测回执 |
| monitor_revise | head、request_id、shape、resistors_k、capacitor_pf、positions、thresholds | 一次完整修改，三个阻值按 R3、R4、R5 排列。双版需同时给 A、B 位置。旧测试全部失效 |
| monitor_finish | head、request_id、action | submit 要求每版都有当前自测。带警告的设计仍可交给独立验收。refer 无需交件 |

比如读取 T06 后可以先测试 B 版，保留电路和 A 版位置，将 B 版改为 1，再用新 head 测试 A 和 B 两版后提交。此例的两份新工程也单独通过原生验收。测试见 [stdio 客户端](../../../tests/test_bench_live.py)。不同工位都可能有效。

**输入边界。** 受控实验内部 Desk 直接处理超过浮点范围的大整数阈值时可能触发 OverflowError。冻结代码保留原状。公开 monitor serve 和 demo 使用 Host，先逐项检查阈值类型和开区间，再进入 Desk。巨大整数、非有限数和布尔值均应拒绝，且不能消耗修订额度。请经公开服务接入。该服务用于受控本地开发，不能对公网开放。

## 观测结果

| 策略 | 通过 / 可行 | 修复 / 初稿失败 | 改动合格首稿 | 自测未报而终评失败 | 工具调用 | 电气采样组数 | 搜索工作量 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 只报告 | 3/9 | 0/6 | 0/3 | 0 | 30 | 24,576 | 0 |
| 标称修订 | 5/9 | 2/6 | 0/3 | 4 | 36 | 15 | 454,136 |
| 容差修订 | 9/9 | 6/6 | 0/3 | 0 | 44 | 40,960 | 771,404 |
| 整套重做 | 9/9 | 6/6 | 1/3 | 0 | 47 | 45,056 | 2,572,186 |

容差修订对三份首稿重新搜索，另有两次仅移动工位、一次只调阈值。三份合格稿原样提交。标称修订遗漏三项动态问题，另一次改完阈值依旧在容差端点失败。只报告策略能检测故障，仍按方案将首稿原样送交独立验收。工作量是搜索计数，不含自测成本和终评，不可折算耗时。

冲突题 T10 单列。只报告交付后电气失败，三个求解策略均转人工。每批共 40 次独立 MCP 会话，在所有决策结束后对初稿和终稿按工况与文件字节去重，共 18 个原生工件。两次完整记录相同。没有真实模型、未见板、审批或人工采纳。已知故障集中在公开夹具中，不能据此预测实际修复率。

## 再现整批

第一条命令离线重演每次工具交互、搜索和数值评分，信任冻结的原生记录。其余命令需要与 [v58](../v58/README.md) 相同的两个独立本地镜像。

```sh
uv run --frozen copperloop monitor check docs/evaluation/v60
uv run --frozen copperloop monitor screen docs/evaluation/v60 --guest "$GUEST_IMAGE" --image "$NATIVE_IMAGE" --out trial-1
uv run --frozen copperloop monitor screen docs/evaluation/v60 --guest "$GUEST_IMAGE" --image "$NATIVE_IMAGE" --out trial-2
uv run --frozen copperloop monitor compare docs/evaluation/v60 trial-1 trial-2
```
