# CopperLoop 与 PCBA-Bench 的差距

[v1.1.2 复评与 Agent App、Agent Eval 双线规划](ROADMAP.md) · [稳定版](v1/README.md) · [开发集清单](v20/README.md) · [逐项证据](v27/README.md) · [中文使用说明](../zh.md)

**两道产品题已完成首次盲测，仍缺少来自多个电路家族的独立产品。** CopperLoop 已经能判断部分电路是否按需求工作，追踪某次失败发生在检查、修改还是交付阶段。现有结果主要是开发样例、故障注入和脚本对照。还不能用它们给模型排名。

## v1.18.8 · 从测量程序到实际选料

[两份工程和四次原生检查](v115/README.md)复核了 [v114](v114/README.md) 的不同选择。两种路径都满足现有静态硬约束。

## v1.18.7 · 跨产品复核余量估算

[计划](TRANSFER_MARGIN.md)和[9,848 套设计的复核](v114/README.md)将违规诊断、余量估计和最终选型分别评分。保留 B06.170 的末位偏差及 L177 的选型反例。

## v1.18.6 · 从八档抽查扩展到全部有效切换点

[双向枚举](v113/README.md)验证 136,935 个设计切换点，19 个余量高估值都在零以下。合格候选均与完整端点一致，仅适用于当前开发夹具与候选表。

## v1.18.5 · 联合估算的收益与局限

[计划](PREFERENCE.md)与[八档对照](v112/README.md)覆盖同一夹具的 175,616 种库存。联合估算消除了所选档位的漏选，仍有 19 个候选的余量估算偏高。最大偏差有所增加。

## v1.18.4 · 端子代理与实存布线代价

[三步计划](GEOMETRY.md)核对 [88 次工程保存](v110/README.md)与[新生成的七种工程](v111/README.md)。工单 629 显示一阶预测在偏好边缘可能低估电气余量。

## v1.18.3 · 全量反例与改线成本

[复评与计划](STOCK.md)完成全部库存对照。[原八点的 29 次误放](v108/README.md)集中在三套设计。[方向筛查与选型](v109/README.md)在相同预算下消除这些反例。当前静态夹具已接近饱和，应检查模型和真实工程之间的差距。

## v1.18.2 · 库存与工具交付

[库存可行性和程序对照](v106/README.md)覆盖同一手柄夹具的 256 张工单。[隔离复演](v107/README.md)在八单上验证 1,314 次调用与 12 份不同的交付工程。抽样中出现零误放的方法仍需在完整离散空间复核。

## v1.18.1 · 多种接法的实存工程

[双版本交付复核](v105/README.md)以焊盘、XML、原理图和 BOM 重建接法及参数。13 份实存项目包含 9 份合格案例和 4 份电气反例。下一步以缺料工单检验选择。

## v1.18.0 · 开放局部电路结构选择

[复评和四步计划](SYNTHESIS.md)将接线决定和工程评分分开。首项[静态审计](v104/README.md)证明固定引脚表会排除另外八种有可行解的接法。

## v1.17.4 · 排序影响交付时机

[五档预算和八点全排列](v103/README.md)表明诊断组最初观察到的增益为 28 次预算下的最大值。平均每种排序多交付 1.886 份，没有改善手柄漏放。

## v1.17.3 · 维修选例的端到端回放

[从测量到工程](v102/README.md)核对 48 次 MCP 会话和 9 份不同的输入或终稿。B05.512 在第 27 次测量达成可交付状态。须再查收益与测量次序、总预算的关系。

## v1.17.2 · 复测成本与修订机会

[8,595 条不同设置的轨迹](v101/README.md)在反序下完全重现。测量器与独立验收分别重算，事后预算敏感性另列。

## v1.17.1 · 工程文件与工具会话对齐

[12 个回放案例](v100/README.md)从实际工程恢复电阻参数，逐条核验隔离程序的测量选择，另行检查 11 份项目的原生结果。

## v1.17.0 · 从漏放追到可复现的测量

[追加测试](v99/README.md)按不同预算复核完整端点。报告保留 64 个抽样顺序、每次测量和单项最差工况，区分整单通过与原因定位。

## v1.16.6 · VP-AUX 六个公开校准名额

[正序与反序](v98/README.md)均复现 0/1 对照。两次自有工程无分，原因未判定。转至[自测与独立验收](SELFTEST.md)。

## v1.16.5 · 整合原理图、两层 PCB 与 BOM

[板级审计](v97/README.md)含语义篡改、断线、双版本原生导出、固定位置的背面避让对照和已知限制。仅限开发仿真。

## v1.16.4 · Switched rail selection
[Compare four networks](v96/README.md) on matched conditions. Use `copperloop railbench check docs/evaluation/v96` for archive review or repeat with a local C11 compiler.

## v1.16.3 · Input protection audit
[Independent energy and waveform checks](v95/README.md) with three matched circuits, two follow-ups and a missing-rectifier negative control. Run `copperloop surgelab check docs/evaluation/v95`.

## v1.16.2 · Deadline evidence
[Read the full-period results](v94/README.md) and reproduce the paired report. All switching measurements remain simulation-only and use ideal 12 V and 5 V sources.

## v1.16.1 · Coupled relay simulation
[Short windows, repeated raw hashes and delay assumptions](v93/README.md). Run `copperloop lampbench check docs/evaluation/v93` to rebuild the decks and rescore 12,553 cycles. Fresh ngspice requires the local inputs and container.

## v1.16.0 · Lamp reference synthesis
[Search and independently measure](v92/README.md) four endpoint graphs under a [new development plan](VELO.md). Use `copperloop lightlab check docs/evaluation/v92` to repeat. Keep the alternative separate from the three selections.

## v1.15.4 · Sampling calibration

[Exact finite recursion and order replays](v91/README.md) show why shared permutations have high between-run variance. Compare functional pass and minimum changes separately. Leave the prior experiment intact.

## v1.15.3 · Search transfer

[The census](v90/README.md) binds 2,048 in-process decisions, 96 isolated MCP sessions and 54 native checks. Different starts on one fixture do not increase independent product coverage.

## v1.15.2 · Native detector fixture

[Two independent rebuilds](v89/README.md) reproduce 26 routed connections. Reject ten structural negatives and distinguish simulated functional failure from agreement between schematic and PCB.

## v1.15.1 · VP-AUX intake

[Fourteen participant-visible inputs](v88/README.md) were bound after freezing the anonymous client. Compare ten margins per design over 2,097,152 operating points in total. This is a development subproblem with ideal supply rails.

## v1.15.0 · Portable participant

[Transfer plan](TRANSFER.md) begins by freezing four guests and a generic bounded interface. The [calibration](v87/README.md) uses the previously measured hub. Local and linear exploration tie but miss different orders.

## v1.14.3 · Meter-guided service

[Two opposite-order batches](v86/README.md) exercise five deterministic programs on the same stock orders. Preserve the decision and evidence distinction for B11. Full corner search saturates the fixture. Move on to product transfer.

## v1.14.2 · Bounded service orders

[Two formulations](v85/README.md) check 74,688 signed margins. Retain both minimum B06 repairs and require a verifiable conflict for each escalation. Stock, edits and stress limits are local to one previously inspected project.

## v1.14.1 · 主动测量与关断
[同一软件的波形对照](v84/README.md)分离写入过早、未发起、拒绝和暂时误使能。两次反向重放记录一致。

## v1.14.0 · 把关断测量接入试验
[四步计划](COUPLING.md)首先校准[被动支路](v83/README.md)，再把测量接到编译后的控制器。

## v1.13.2 · 扩展坞复评
[公开评分](v82/README.md)显示本地通过不保证上游高分。新增重复焊盘、孔径、锡膏和网络编号反例，下一轮检查关断与短路恢复的测量假设。

## v1.13.1 · 跨文件变更
[独立交付与检查](v81/README.md)覆盖两版 KiCad、控制器、原板变更边界和制造输出。保留实际首次失败和库差异。

## v1.13.0 · 从单板到整机
[四步开发计划](HUB.md)首先验证公开题的控制器。[两份记录](v80/README.md)保留旧读数导致的错误和修订后 2,884 帧结果。关注未做的电路验证。

## v1.12.3 · 返修工作台与独立读回

[四组决策](v79/README.md)反序重跑相同。提供六工具 stdio MCP、单单签收、另进程重验和归档复核。既有测量规则饱和，不能证明重试价值。

## v1.12.2 · 单线返修的通过样本与拒绝证据

[逐工单证据](v78/README.md)。保留同网提前搭接的 DRC 通过反例、P06 的单边下界和不能达标的手工返修。核验命令 `copperloop rewire check docs/evaluation/v78`。

## v1.12.1 · 从方格到边界拟合

[依据与限制](v77/README.md)覆盖有向边界、层间连接、浮岛、薄缝、材料和接触误差。对照相同 KiCad 读取与端口，保留数值差异。Linux CI 增加原生窄线阻值测试。

## v1.12.0 · 直流压降与差分电流取样

[方程、接触假设与反例](v76/README.md)。两份独立重跑记录一致。将可选 SciPy 求解和静态读档分开，CI 必须实际保存、读回窄铜条、断线和不支持的焊盘。已知边界样点可能低估窄线电阻。

## v1.11.3 · 限定验收状态的读取范围

[封闭复核](v75/README.md)保留状态歧义、冲突、超时和未评分。命令 `copperloop disclosure check docs/evaluation/v75` 只读归档。两稿均无可解释类别。本轮不继续探测。

## v1.11.2 · 封存笔座选型与终评

[结果与复核步骤](v74/README.md)。七文件核对，KiCad 双版本与两个步长的 ngspice 交叉验证。8 次外测保留原始次序，分差均为零。禁止由此归因。按型号校验的公开偏压图只保留指纹和少量派生点，离线复核不访问网络。测前锁定的外测脚本保留局部导入顺序。

## v1.11.1 · Diagnostics

[Fixed design comparison](v73/README.md), local numerical checks and exact timing bounds. Keep all stages separate. New evidence concerns one public design. [Plan](DIAGNOSIS.md).

## v1.11.0 · Public dock delivery

[Review](DOCK.md) and [reproduction](v72/README.md). One hand-authored design on one known public item. Preserve both initial partially scored trials. Distinguish the upstream verifier from KiCad checks and the offline delivery audit.

## v1.10.2 · Panel submissions

[Read the protocol and limits](v71/README.md). Two matched feedback policies and a strong joint solver run in separate, networkless guests. Audit the sealed archive, inspect individual failures and grade a supplied canonical project with the native worker. Treat the two batches as a repeatability check.

## v1.10.1 · Shared decoder and routing

[Matched order results](v70/README.md) for six policies, 69 distinct routes and 21 measured engineering projects from one panel. USB and other physical interfaces are outside the fixture. No new model results.

## v1.10.0 · 九键和弦面板

[复评与计划](CHORD.md) · [测量与误判对照](v69/README.md)。两批各 14 个原生工况，网表和无标签铜几何交叉核对，双端点与两种步长动态扫描。单修饰组已经饱和，仅作回归。

## v1.9.2 · Local order review

[Local orders](v68/README.md) · True stdio clients compete, reconnect and propose. The host verifies stored evidence and reruns KiCad and ngspice before a single export. Offline review is available through `copperloop orders check docs/evaluation/v68`. This is controlled workflow regression.

## v1.9.1 · 必要来源的版本刷新

[配对变更复核](v67/README.md)在三组策略下各跑十六个主任务与四项控制。首次读到变化值之前的 24 对可见记录相同。复核按当前修订号和本场实际回执放行。

## v1.9.0 · 工具取证与双站交付

[任务与结果](v66/README.md)包含信息上界、实际工具记录、猜中与证据充分的区别、独立装配及原生负载交换测试。已知分支策略达到二次查询的理论上界，后续测工单变更与授权失效。

## v1.8.3 · 单次决定与还原

[本地操作和证据](v65/README.md)涵盖原样沿用、三种改动、拒绝、失效、越权和还原。每批 18 次复核、26 次工程验收、34 次仪器检查。保留工单、状态与真实原生结果的内容摘要。下一阶段见[工具取证计划](DECISIONS.md)。

## v1.8.2 · 更换负载后的局部修改

[验收与复跑](v64/README.md)基于三块获准开发板。两个电路族上的检查式固定方案与搜索效果相同，计量单位分别为 33,312 和 155,028。保留首次中断记录。两批完整试验逐字节一致。

## v1.8.1 · 公开验收与交接

[复核方法](v63/README.md)锁定六份公开记录。两套目录分别在独立容器间交接合成标记。导入对照逐项列出任务、执行环境和单侧分值变化。后续工作见[本轮计划](PORTABILITY.md)。

## v1.8.0 · 反相比较器与共享物料验收
[工单、原生结果和试算入口](v62/README.md)涵盖 3,000 种开漏配方、五档下拉与 11 项对照。C5 只有一个共同解，C7 的两种负载却只能各自合格。两次复验的 36 份决定和 19 组原生工程记录一致。限定模板，已知开发输入。

## v1.7.3 · 采样保持与程序复核
[离散枚举和证据](v61/README.md)覆盖五种夹具、六个初稿。每一版根据已保存工程和实际执行的控制程序验收。S2 与 S3 共享工况，只在时序起点上不同。联合搜索已在有限开发范围饱和。

## v1.7.2 · 单次修订工具与验收

[十份首稿四种策略](v60/README.md)分别通过 3、5、9、9 份可行初稿，每组分母 9。不可行工单单列。标准输入输出服务只交付副本。

## v1.7.1 · 交付证据入口

[离线档案复核](v59/README.md)保留 96 场模型尝试、12 场确定性对照、71 份交付的第二意见。8 项开发实验和 10 道官方题的校准单列。参见[阶段评审与计划](DELIVERY.md)。

## v1.7.0 · 联合选型与位置选择

[双版读口](v58/README.md)的四种策略分别交付 1、3、4、4 道可行工单，冲突题单列。两批各 25 项原生验收记录一致。100 对工位有 19 对可用，已知合格配方只有 3 种。仍只有一块合成板，未调用模型。

## v1.6.7 · Incremental contact regression

[Repeated static evidence](v57/README.md) confirms 32 of 32 known decisions using frozen v56 native measurements. The study adds no projects or native trials.

## v1.6.6 · Diagnostic and power audits

[Bridge witnesses](v54/README.md) account for all 32 recorded observations. Retained the [zero-dispatch preparation error](v55/README.md) and the [failed power correction](v56/README.md) with its additional eight controls.

## v1.6.5 · Native reader audit

[Two blinded dispatches](v53/README.md) reproduced 24 cases. The primary reader distinguished the pairs. The second rejected every equivalent copy. Retain this negative result before repairing symbol interpretation.

## v1.6.4 · One-shot review

[One physical observation per draft](v52/README.md) preceded 36 decisions and nine failure injections per replay. All nine controls were declined. One previously unlisted contact-order difference affected three paired rows.

## v1.6.3 · Local observations

[Four paired orders on three projects](v51/README.md) cover full, masked and added-obstacle conditions. Two independent batches reproduced all decisions. The strict evidence check withholds one masked outcome. No live model ran.

## v1.6.2 · Source review and participant visibility

Run `copperloop lineage check docs/evaluation/v49` and `copperloop lineage isolation docs/evaluation/v50` offline. The [source queue](v49/README.md) has no authority to allocate a holdout. The [participant runtime](v50/README.md) tests fixed marker paths and two ways to receive the input.

## v1.6.1 · Local draft recovery

[Protocol and operating guide](v48/README.md) · [Fault schedule](v48/PLAN.md). Acknowledgements and tool charges are counted independently. Keep the latest client checkpoint digest outside the session. No new source or model is involved.

## v1.6.0 · Cross-board port transfer

Use [v47](v47/README.md) for current native calibration, [v45](v45/README.md) and [v46](v46/README.md) for unresolved incidents. The public layout solver consumes full geometry and selects within one fixed circuit family. No held-out score is available. Follow the [app and evaluation plan](ITERATION.md) for the next tests.

## v1.5.2 · 可达性决定修复率的解释

[一步修订实验](v44/README.md)把检测、修订方向和原始难度单列。自测全网格的一步可修比例仅为失败稿的 2.10%，独立复核样本中对应比例达 60%。完整诊断在分层样本通过 15/24。标称诊断和去短路诊断均通过 11/24，但各自错过了不同的 4 份。保留 6 份缺失纹波测量的已知失败，不推算模型能力或自然任务成功率。

## v1.5.1 · 交付决策与工程验收分开记录

[8 次真实 MCP 会话演练](v43/README.md)留下 6 份独立验收合格的候选，只有 2 份经过批准并导出。初稿过期、拒绝、超时以及自测覆盖不全均单列。实际走线断开时电路自测仍可通过，须依靠原生预检识别。下一步评估不同自测策略和修订策略的实际影响。

## v1.5.0 · 从替换元件到扩展电路

[第二轮计划](NEXT.md)的首个阶段已完成。[真实项目扩展](v42/README.md)允许多种电路，独立核对原功能、新端口和故障响应。限定搜索已能解决这个工单，后续在参与者侧增加局部查询、独立自测与修订，把对照从最终成功细分到失败识别与修复，再验证跨来源迁移。

## v1.4.1 · 首个真实支路回归

[SNS07](v41/README.md)说明可从相同交付独立复验结构和行为。有限选项的覆盖率很高，不适合用作模型区分题。将其定位为回归工单，后续增加必须自主连接、放置和走线的扩展。

## v1.4.0 · 把原稿保留纳入比较

[修订对照](v40/README.md)中，整份替换的功能通过数更高，局部修订通过且保留偏好的数量更高。两次人工升级均发生在供电扩展。CSV 行序对同一组失败项的影响已单独复盘，16 份文件均重新执行原生终评。没有开展模型测评。

## v1.3.1 · 从结构筛查转向功能验收

[第二批 32 份工程](v39/README.md)中三个家族具备开发与留出来源，指示与显示家族仍然缺合格的开发板。下一阶段在六份结构通过的开发来源中寻找可验证的电路行为与局部变更，先核对来源、元件额定值、工作点和现有故障。独立封存开发与留出阶段。

## v1.3.0 · 独立来源仍是瓶颈

[第一批工程准入](v38/README.md)中，固定开发组为 0/3，留出候选为 1/3，候补为 1/3。暂时不能组织跨产品模型比较。需要扩充独立来源，保留所有受阻样本和证据，然后为结构通过的工程建立行为验收与故障对照。

## v1.2.0 · 工程变更审查

[八份脚本首稿](v37/README.md)和两次额外错误候选已完成原生验收。审批、拒绝、过期、恢复和修改后失效均有本地测试。现在仍缺同一诊断下模型独立改稿的证据。[外部公开题](external/README.md)单列环境兼容性，不进入自建留出集。

## v1.1.3 · 评分器审计

[59 份模型交付和 12 份基线](v36/README.md)在两次原生执行中复现。独立交流复核能判定历史七份未决设计。下一步需在新产品上验证预检和限次修订对终评的净影响。

## 先看一份设计如何失败

在仓库根目录运行以下命令。第一次安装依赖后，可以断网生成单文件报告。打开 `runs/benchmark.html`。

```sh
uv sync --locked
uv run --frozen copperloop suite report docs/evaluation --out runs/benchmark.html
```

1. 在「提交自检」选择 ColdFire。最初设计在 200 µs 时达到 0.500283 V，越过 0.48 V 上限。标称自检没有测到这个工况。完整自检发现了问题，原样提交仍失败。修订后该点降至 0.473594 V。[36 次脚本试验](v28/README.md)的全部差异都集中在这一个项目。
2. 在「制造复核」选择跨网络搭桥。原板 DRC 保持通过，导出的正面铜层将 VIN 与 GND 接在一起。检查器从图形位置重建连接，不依赖网络标签。[44 份原始制造对照](v30/README.md)中有 36 份通过，只有 13 份满足整项工单。
3. 在「跨板对照」查 D04 原板。相同 PCB 在 D05 新增的 20 µs 工况下低于下限。加入控制器试验后，共有 [5 个文件](v31/README.md)同时出现过成功和失败。按文件给设计贴唯一的“好板”标签会丢失需求上下文。
4. 在「双口供电」选择 0400。普通输出在阈值处舍入，三种步长的波形可解开这次争议。再单独关闭冷启动检查，会错误放行 20 种设计。参见[数值复核](v29/README.md)和[评分项对照](v32/README.md)。

## 对照论文的实际范围

[PCBA-Bench 论文](https://arxiv.org/pdf/2612.43456)第 2、3 节和附录 B、C、D 描述下列范围。论文中的任务、提交和产品是不同统计单位。[外部兼容性记录](external/README.md)运行了公开十题的空提交与参考解。没有在这些题上运行参评模型，不能直接比较分数。

| 比较项 | 论文 | CopperLoop 开发版 |
|---|---|---|
| 任务规模 | 七个领域的 42 个虚构产品、100 道任务，采用真实器件 | [锁定清单](v20/README.md)含 23 个变体，涉及 4 个既有 KiCad 示例工程和 4 组自建需求。P01、K01 单独列为试点。[两个合成产品](v34/README.md)共用载板，已完成 24 场模型盲测和 12 场基线对照 |
| 设计自由度 | 43 道从需求设计、33 道新增功能、24 道工程变更 | [空板](v16/README.md)、[供电扩展](v23/README.md)和[替代选型](v25/README.md)均有原生样例。新三端口任务由参与方决定电路、选型和布线并交付四份文件，出图格式受限 |
| 工程验证 | 电路、物料、制造、负载、故障与部分固件联合验收 | 已覆盖有限的无源及指示灯模型、双层圆形通孔制造图和[受限 RV32I 程序](v18/README.md)。缺少复杂有源器件、真实供应链和整机交互 |
| 模型证据 | 四组模型与执行框架，每组每题一次，共 400 次 | [旧版 H2](v1/H2.md)有 13 次模型实际运行和 35 个未执行名额，任务范围不同。T00 有一份 Agent 开发样例和两份脚本对照。[H01、H02](v34/README.md) 四个模型每题各三轮，共通过 8/24。[三档预算消融](v35/README.md)在同两道题上新增 72 场，通过 8、15、18 场。七次仿真异常已复现，原成绩保留 |
| 评分审计 | 固定 377 份提交重评，并按日志追查失效条件 | [65 组重复走线](v22/README.md)和[位移边界](v26/README.md)可逐件核对。另有 [101 份精选对照](v27/README.md)的 1,276 项验收状态。首次盲测有 8 个通过的设计源文件指纹，来自 3 个模型。两次原生评分汇总相同 |

## 下一轮如何判断有进展

[前一轮计划](ITERATION.md)已经完成。现可从[交付证据](v59/README.md)追溯旧版评分器异常和提交前预览。[新阶段](DELIVERY.md)优先让参与者选择自测条件、修订设计并提交，随后引入读数时序和不同功能的产品。公开练习、脚本对照和独立留出结果分开报告。

## 复现边界

报告使用归档证据重新计算汇总。它不重新运行 KiCad、ngspice 或模型。原生步骤见每个实验的 README。不同实验复用了板卡和对照，不能相加当成独立样本。v11 至 v35 是实验记录目录。产品题由 blind 命令管理，首次盲测由 cohort 命令复核，[预算消融](v35/README.md)由 budget 命令复核。旧交互报告不包含密封题或新样例。
