# CopperLoop 复现实验

[项目说明](zh.md) · [快速运行](zh.md#快速运行) · [English guide](reproduction.md) · [版本历史](../CHANGELOG.md)

在仓库根目录运行命令，输出请使用新路径。各期实验保留了当时使用的配置和数据，比较结果前请先核对相应协议。下载板卡需要联网，主动调用模型可能产生费用。

<details>
<summary>库存、测量策略和工程交付 · v1.17–1.18</summary>

## v1.18.8 · 将选型差异追到原理图、PCB 和 BOM

[两份可复核的工程](evaluation/v115/README.md)使用相同走线。更换三颗电阻后，最低识别余量增加 1.364262 mV。两版 KiCad 均无错误，仍记录 10 版的封装库警告。

## v1.18.7 · 能发现违规，也可能选错设计

[两种电路、四种方法](evaluation/v114/README.md)的复核发现，固定抽样在手柄上找到了所有违规项，却错过余量最大的设计。两种主动方法在本轮交付选择上并列。

## v1.18.6 · 输入工单查看每次换方案的原因

[生成离线查看页](evaluation/v113/README.md)，在 175,616 种库存中查询余量、改线量和过孔变化。偏好超过库存能力时明确显示回退原因。

## v1.18.5 · 逐单解释电气余量和改线代价

[查看八档结果与复现命令](evaluation/v112/README.md)。在 200 mV 档，联合估算找回了 945 张漏选工单，每张合格工单平均多改约 0.675 mm 走线。可单独查询用户偏好、测量轨迹与库存上限。

## v1.18.4 · 对照实际布线成本与电气余量

[从实存工程恢复中心线变化](evaluation/v110/README.md)后，[五种排序](evaluation/v111/README.md)完成相同数量的合格工单。优先少改线把平均增删长度从少端子组的 22.338 mm 降至 19.924 mm，更多设计落在示例余量偏好以下。

## v1.18.3 · 从抽样零误放到全域反例

[全部库存](evaluation/v108/README.md)暴露 29 次误放，原八点从未测试 V12 的高端。[按电路响应选择工况](evaluation/v109/README.md)后，当前夹具 172,467 种有解库存全部交付。离线页可对照六种程序和少改接的代价。

## v1.18.2 · 从缺料到改接和交付

[256 张开发工单](evaluation/v106/README.md)中，116 张必须改接。八点自由组完成 254 张，但另有 101 张原接法可行的订单仍被改接。[80 次隔离工具会话](evaluation/v107/README.md)验证前八单的工程交付，保留标称误放与人工复核。

## v1.18.1 · 从工程回读接法，验证结构和电气要求

[13 份工程](evaluation/v105/README.md)均通过两版 KiCad 结构检查，4 份未满足静态电气要求。用离线比较页检查门限、电阻接法、线长及原生告警。

## v1.18.0 · 让不同连法接受同一套验收

[开放三个电阻端子](evaluation/v104/README.md)后，12 种接法中 9 种有解，6,144 套选型里有 268 套通过静态工况。两种算法和两批 ngspice 仿真分别核对余量与节点读数。[下一轮计划](evaluation/SYNTHESIS.md)继续验证工程交付与程序决策。

## v1.17.4 · 测量先后如何影响修复收益

[全部 40,320 种顺序](evaluation/v103/README.md)中，28 次预算下只有 20% 让扩展坞诊断组多交付。原装组始终完成 6 张，手柄组始终漏放 55 份。原程序回放 51,570 条轨迹复核计算。

## v1.17.3 · 从第一处故障回放到实际交付

[八个选例](evaluation/v102/README.md)在两批隔离 MCP 中产生 24 对可重复的决策。每批仅查标称会漏放四份，固定测试修复一份，优先复测拒绝点修复三份。离线回放可查看测量、替料与工程回读。案例经过筛选，不用于估计总体表现。

## v1.17.2 · 改件与复测共享预算

[五种策略](evaluation/v101/README.md)在同一成本上限下比较测量与纠错。复用反例的优势集中在 B05 的 27、28 次预算窗口。报告另列未放行、错放和额外改件。

## v1.17.1 · 从工程文件回读后自主选测

[11 份工程与 72 次隔离会话](evaluation/v100/README.md)复现既有反例。两批共 1,296 次 MCP 调用，独立核对测量、预算和原生结果。

## v1.17.0 · 追加几次测量才能发现漏检？

[自测与终评](evaluation/v99/README.md)对照 9,848 组设计和工况。扩展坞正交组测 8 次已无整单漏放，仍漏诊 10 项。主动选点测到第 12 次才同时消除两类漏检。两款已见产品，不含模型评测。

</details>

<details>
<summary>电路模型和产品交付 · v1.12–1.16</summary>

## v1.16.6 · 第三份交付的公开校准

[两批对照有效](evaluation/v98/README.md)，自有工程两次验证均未得到分数。按原定名额封存，保留未知。新增双层板交互页，可按器件、网络与探针定位。

## v1.16.5 · VP-AUX 整板交付

[60 件、140 个端点、26 个网络](evaluation/v97/README.md)。人工指定位置，程序生成图板和走线。两版各重建两次，双版本 KiCad 均无错误。三条受检线下的地铜投影缺口归零，增加两个过孔。保留 47 个 KiCad 10 封装警告。

## v1.16.4 · 双轨开关仿真与独立回放
[120 个组合](evaluation/v96/README.md)对比两档反馈与两档纹波电容，保留 12 V 越界、删脉冲和错阻结果。独立仿真只检验给定开关输入下的状态方程。

## v1.16.3 · 反接、脉冲与器件工作点
[400 组双批次仿真](evaluation/v95/README.md)分别记录保护电压与手册工作点。初版钳位电压达标但电流不足，追加两档偏置后保留一档作为后续仿真的输入。热和安全工作区仍未验证。

## v1.16.2 · 接点与恢复时点实测
[完整观察窗](evaluation/v94/README.md)每批记录 1,329 万个仿真采样点。正常组 12/12，两个接点超限负例均拦截。运行 `copperloop holdbench report docs/evaluation/v94 --out hold.html` 查看切换波形和逐周期读数。

## v1.16.1 · 开关瞬态与故障恢复
[36 组双批次仿真](evaluation/v93/README.md)捕获到灯光正常且接点电流超限的反例。手柄、热敏分压、控制器和两种灯串联合建模，明确区分平均电流、纹波和未覆盖的长时行为。

## v1.16.0 · 目录选型和温控网络生成
[静态节点复核](evaluation/v92/README.md)显示，标称更准的方案在压力下越界。联合搜索把尾灯范围收窄到 45.19–54.29 mA。电路框架由人设定，程序生成分压和温控连接。

## v1.15.4 · 固定抽样顺序低估了基线

[顺序敏感性复评](evaluation/v91/README.md)完整重现原来的 62/512。均匀随机顺序下，预计有 180.79 个起点能做到最少换件，311.22 个能满足功能。邻近搜索只在最少换件指标上高于随机均值。保留原始成绩并列展示。

## v1.15.3 · 同一程序迁移到第二款产品

[512 种起点](evaluation/v90/README.md)上，线性估计找到 347 个最少改件解，邻近搜索找到 241 个。96 个隔离抽查会话与本地扫描一致。27 套可行目标均有双版本原生检查。单一抽样顺序的结果须谨慎解释。

## v1.15.2 · 五套能打开的原生子工程

[手柄窗口电路](evaluation/v89/README.md)包含 13 件和 34 个连接引脚。五套选型均通过图板一致性检查，只有两套符合稳态要求。KiCad 10 仍有 13 条封装库差异警告。仅作模拟开发。

## v1.15.1 · 第三款公开产品的手柄子任务

[独立静态复核](evaluation/v88/README.md)发现一种杆位逻辑正确、故障接点电流却超限的组合。512 组中有 27 组满足局部判据，五个代表选型经过两轮仿真。整机和安全时序未测试。

## v1.15.0 · 只给测量结果，能修好几张工单？

[受限搜索](evaluation/v87/README.md)只接收档位与余量。邻近和线性两种方法各解决 6/9，两者都错过 B10。三张超界任务未误放行。六份导出工程与上次原生复验的文件逐字节一致。

## v1.14.3 · 哪些反馈真的改变了决定？

[五种 MCP 策略](evaluation/v86/README.md)的通过数分别为 2、2、7、11、12。名义计算增加 11 次预览后修正 4 项，容差枚举以更少调用拿到满分。实际保存的九种工程已分别复验。单产品开发回归，没有模型调用。

## v1.14.2 · 换一颗、换两颗，还是转人工？

[开发工单](evaluation/v85/README.md)以同一台扩展坞为起点。12 张工单中两张可保留，三张最少换一颗，四张最少换两颗，三张在限定动作内有可核对的冲突。已为七个不同工程分别复验两版 KiCad。10 版原有八处孔距错误仍在。

## v1.14.1 · 用实际固件观察短路恢复
[150 个会话](evaluation/v84/README.md)逐帧记录测量、使能与回执。三次人为传感器故障只看末帧都会漏检，时序报告支持逐事件复查。

## v1.14.0 · 关断时的一帧误读
[瞬态读数](evaluation/v83/README.md)记录 108 个同板工况。两个步长的最大差为 53 µV。6 个压力工况只短暂进入允许恢复的电压范围。

## v1.13.2 · 独立扩展坞的公开评分
[两次对照](evaluation/v82/README.md)得到相同的 0 / 0.26 / 1。报告支持切换板上支路、批次、KiCad 版本和固件帧号。没有模型排名或分项归因。

## v1.13.1 · 原板上的第二条附件电源
[八层扩展坞](evaluation/v81/README.md)增加 19 个器件，保留 723 段原走线。两批工程完全相同。KiCad 10 仍显示原有八处孔距错误。

## v1.13.0 · 一次电源切换中的旧读数
[扩展坞控制器](evaluation/v80/README.md)在 29 个场景中逐帧比较两种指令集，复现并修正了一帧过早就绪。10 个故障变体均被检出。尚未评测整机。

## v1.12.3 · 从测量到返修的 MCP 工作台

[两批 48 个隔离会话](evaluation/v79/README.md)中，四组规则程序每批分别做对 2、4、6、6 张工单。两组测量程序均交付五张、复核一张，未触发重试。可在 `copperloop wirelab report docs/evaluation/v79 --out wire.html` 生成的页面逐项查看折线与真实查询序列。一板六单，无大模型成绩。

## v1.12.2 · 只准改一根取样线

[六张工单](evaluation/v78/README.md)有两张应保留、三张可返修、一张需转人工。两对工单在相同工程和禁布区下只改变精度预算。手工对照接受实际文件和有限元验收，暂不计入 Agent 成绩。

## v1.12.1 · 铜条旋转后，阻值应该变吗？

[贴边三角网格校准](evaluation/v77/README.md)保留了首轮 151 个未测得的设置。修正后 336 组解析校准全部在 0.1% 以内，方格法在 207 组超过 5%。五种接法均重新读回铜形，结果只用于局部数值估计。通过 `copperloop sheetfem report docs/evaluation/v77 --out rotated.html` 查看对照。

## v1.12.0 · 网表相同，读数为什么不同？

[直流取样](evaluation/v76/README.md)从重新铺铜的四层板读回铜形。250 mA、局部接触假设下，直接取样约多读 0.19–0.21 mA，改接负载端约多读 2.35–2.39 mA。五种接法的交互对照页可用 `copperloop sheetdc report docs/evaluation/v76 --out sheet.html` 生成。模型估计，另保留窄线网格反例。

</details>

<details>
<summary>整板集成与工程审查 · v1.5–1.11</summary>

## v1.11.3 · 同分时能否定位差异？

[验收复核](evaluation/v75/README.md)再次得到 0、1、0.29、0.29。两份自制稿各十项预定类别均未能确认状态。保留未知，不按得分推测电路故障。后续[独立测量](evaluation/INSTRUMENTS.md)单列。

## v1.11.2 · 换一颗电容后，外测分数变了吗？

[同封装选型](evaluation/v74/README.md)在 4,495 种组合里找到了唯一只换一件且满足本地目标的方案。压力条件下落入电压范围的场景从 168 增至 204，共 216 个。两批交换先后顺序，原版和改版终评都是 0.29。可在 `copperloop dockeco report docs/evaluation/v74 --out eco.html` 生成的页面中对照典型偏压和响应延迟下的余量。规则程序，一款公开产品，无实物测量。

## v1.11.1 · 部分分诊断

[固定同一设计](evaluation/v73/README.md)改用临时目录后，告警消失，外部分数不变。另用电荷守恒和 ngspice 检查 216 组假设，48 组末端电压越界。可通过 `copperloop dockdiag report docs/evaluation/v73 --out surge.html` 交互查看。假设场景不能直接解释失分。

## v1.11.0 · PCBA-Bench 公开题首次独立交付

[自制四层笔座](evaluation/v72/README.md)两批均得 **0.29**，空提交 0、参考解 1。KiCad 两版无原生错误，外部终评仍只获部分分。运行 `copperloop dock report docs/evaluation/v72 --out dock.html` 查看回执与理论取样换算。单一公开开发题，不计盲测。

## v1.10.2 · 预检能修好几份设计？

[九键面板接入](evaluation/v71/README.md)支持目录和 stdio MCP。只回成败交付 2/6，给出冲突键交付 4/6，先在本地联合求解交付 6/6。两张无解单另列。运行 `copperloop panel report docs/evaluation/v71 --out panel.html` 可逐次查看。这是一个已知产品的确定性程序对照。

## v1.10.1 · 多组和弦共同验收

[八张工单](evaluation/v70/README.md)。分别能用的按键组合可能无法共用一张键表。四种联合方法都通过六张可行单，另两单逐项核对无解证据。优先布线预计线长最短的六种接法，总成本比强制保留六类不同接法低 41 格。

## v1.10.0 · 九键和弦面板

[交付与复验](evaluation/v69/README.md)。点击交互面板查看不同按键产生相同读数的原因。最优固定板覆盖 11/16，双模板和按单放一颗管均为 16/16。可导出 KiCad 工程、BOM 与 C99 解码器。一个合成产品，未增加模型样本。

## v1.9.2 · 本地工单服务

[运行工单](evaluation/v68/README.md)。分版许可撤销后，客户端只需重问许可并提交人工复核。恢复同一许可仍须重新验收和批准。两批结果一致，每批 4 单、2 次导出、13 项拦截检查。全程使用本地规则与模拟宿主。

## v1.9.1 · 工单变化后的重新规划

[按来源刷新凭证](evaluation/v67/README.md)。16 次变更后，原方案有 10 次结论仍然正确，只有 4 次依据有效。重新获取失效和新增的必要条件即可恢复到 16/16。另列两次整单撤回和两次恢复分版许可。

## v1.9.0 · 有限查询下的分版决策

[查看六种 MCP 查询策略](evaluation/v66/README.md)。八种开发情境中，两次固定查询最多支持四次有据正确决定，按范围选择第二问支持全部八次。相对三项全查，模拟用户询问从八次降至四次。可导出 W8 的两套独立工程和装配差异表。

## v1.8.3 · 工程与采样程序共同审批

[复核一份交付](evaluation/v65/README.md)。只改时序也会生成独立审查，决定前重新验证工程和仪器。两批各十二个本地场景中，三份批准件均成功还原。另有一份功能合格的候选因多改件被阻断。[下一轮计划](evaluation/DECISIONS.md)转向信息不完整时的工具使用与分版交付。

## v1.8.2 · 采样仪替换与最小改动

[查看六种策略的修改代价](evaluation/v64/README.md)。四份工程、20 个起点。优先保留原稿，再尝试一套预选阻值与时钟，在全部 16 个可行起点上与联合搜索得出相同改动，另有四单转人工。原生复核使用 KiCad 与 ngspice。

## v1.8.1 · 外部校准复核

[按题查看 PCBA-Bench 十道公开题](evaluation/v63/README.md)的空提交、参考解、诊断与目录交接。历史对照成对通过 3/10，二十场中七场未评分。两批自制标记交接均为 10/10，未增加官方执行或模型调用。

## v1.8.0 · 换料后能否保持触发窗口
同引脚的开漏器件能通过图板检查，却未必能拉高接收端。单块自制板上，直接替换、只加上拉、标称搜索、容差搜索在七份可行工单上分别通过 0、1、3、7 份，另有两份冲突单。[试选电阻、导出工程并复验](evaluation/v62/README.md)

## v1.7.3 · 什么时候必须同时改程序和电路
同样 112 µs，等待和接通的分配会改变读数。四份失败初稿中，单改程序和单改硬件各救回一份，联合搜索修复四份。两批复跑一致。结果限于同一合成载板。[制作双版工程和复查程序](evaluation/v61/README.md)

## v1.7.2 · 在 MCP 会话中自测和修订

[双版设计工作台](evaluation/v60/README.md)可按版本自选测试、改稿一次、导出工程并独立验收。容差修订和重做都完成 9/9，前者没有改动已合格的三份初稿。只用标称值漏掉四次终评失败。

## v1.7.1 · 同一道题能否连续三次通过

[96 场历史实测](evaluation/v59/README.md)按实验和预算分开。80k 下 8 组至少成功一次，只有 3 组三次都过。两题共用一块载板。预览、交付、用量和影子重评均可追溯。

## v1.7.0 · 两路信号共用一个模拟读口

[双版设计复核](evaluation/v58/README.md)中，同一份旧设计在 A 版通过，在 B 版因采样残差过大失败。中位负载选型和联合规划均完成四道可行工单，后者在双版合计少用 10 mm 走线。运行 `uv run --frozen copperloop multiplex report docs/evaluation/v58 --out twin.html` 查看图板、电平和 100 对位置。结果限于同一自建载板的确定性开发实验。

## v1.6.7 · 保留原工程的接地定义，单独检查新增接点

[两轮静态复核](evaluation/v57/README.md)均接受 12 份等价稿，按预期原因拒绝 20 份缺陷稿。复用了已有原生证据，32 份样本的其他检查均未改变。这些结果仅说明已知问题得到了修正。

## v1.6.6 · 诊断换序与原理图接地复核

[两对象换序复核](evaluation/v54/README.md)解释了 8 份提交的 32 条旧记录，并保留了原结论。[接地复核](evaluation/v56/README.md)识别出 8 份新增缺陷，但对旧工程接地的判断过严，全部 32 项中仅 16 项判定及原因均获确认。

## v1.6.5 · 独立复核发现系统性误拒

[四份工程派生的 24 份提交](evaluation/v53/README.md)只提供 KiCad 文件和 BOM。原生检查通过 12 份等价改写并拒绝 12 份真缺陷，静态复核因未识别自定义全局接地符号，误拒全部等价改写。两轮均复现。跨框架比较暂停。

## v1.6.4 · 一次预检后，整份重算还是只改故障通道？

[相同 12 份首稿](evaluation/v52/README.md)上，只报告、全量重算、局部修复分别确认通过 4、11、10 份，每组各有一份争议。全量重算修改了全部 4 份合格首稿，局部修复都予以保留。运行 `copperloop revise --help` 查看独立复核、显式采纳和副本回滚命令。

## v1.6.3 · 只看局部信息，能否重新规划？

[四项开发工单](evaluation/v51/README.md)在完整观测下全部通过。只给板框时，三份交付未通过物理检查，一份因两轮诊断摘要不同而保留争议。在原测试点加禁布区后，两项成功移位，两项拒答。运行 `copperloop fieldwork report docs/evaluation/v51 --out runs/fieldwork.html` 可查看查询窗口与布局变化。

## v1.6.2 · 来源复核与参与者隔离

[来源筛查](evaluation/v49/README.md)覆盖 16 组已知派生，另有 3 组共用二跳参考块触发高相似度。实际六组均保留人工复核。[执行隔离实验](evaluation/v50/README.md)比较直接输入与 MCP 选型，保留四类测试标记的可见和不可见对照。

## v1.6.1 · 找回已写入的工具回执

[十次真实进程演练](evaluation/v48/README.md)中，八次进入待审批，一次因缺少自测被拦截，一次在三次发送均未确认后转人工。重复发包不会重复修改同一份本地草稿。九次原生复核对应同一个设计，均未自动批准。

## v1.6.0 · 跨板电路扩展与断点核验

[三块公开开发板、四道工单](evaluation/v47/README.md)均由确定性程序通过。评分器拦截了一份通过 DRC 却损伤原有 VBUS 铜区的设计。23 个对照中，20 个逐字节一致，其余 3 个经保存板上的断点核对后确认。前两轮未通过的校准记录完整保留。执行 `copperloop transfer report docs/evaluation/v47 --out runs/transfer.html` 查看离线报告。下一阶段见[迭代计划](evaluation/ITERATION.md)。

## v1.5.2 · 自测、诊断与修复

[七种策略](evaluation/v44/README.md)对比 4,284 种参数组合，再对分层抽取的 24 份初稿执行原生验收。完整诊断通过 15 份，标称诊断通过 11 份，九组检查后改最近档通过 6 份。分层样本有意提高了一档可修案例的比例。没有模型参与。

```sh
uv run --frozen copperloop contrast report docs/evaluation/v44 --out runs/contrast.html
```

## v1.5.1 · 恢复会话与审批修改

[Studio](evaluation/v43/README.md)通过 8 个 MCP 工具提供局部查询、编辑、自测和提交。宿主独立检查变更并决定是否导出副本。8 次脚本演练均经历一次进程重启，17 份提交、交付及回滚记录均与对应的原生验收一致。没有模型参与。

## v1.5.0 · 给真实开发板新增电路

[端口扩展](evaluation/v42/README.md)允许自定电路连接、器件、摆放和走线。两种不同拓扑均通过，十二份故障交付被拦截，其中五份通过了图板检查。另有一次仿真器缺失，单列为未决。搜索基线消耗 48/256 个单位即通过。全部来自同一块开发板，没有开展模型评测。

```sh
uv run --frozen copperloop extend report docs/evaluation/v42 --out runs/extension.html
```

</details>

<details>
<summary>产品来源、工程变更与盲测记录 · v1.1–1.4</summary>

## v1.4.1 · 真实工程的电容变更

[开发板 SNS07](evaluation/v41/README.md)两轮各 224 个角点，原生测量记录一致。8 个候选料号中有 3 个满足支路仿真要求，覆盖两档标称容量。仍需工程与采购复核。

## v1.4.0 · 局部修改与整份替换

[16 份首稿的配对比较](evaluation/v40/README.md)中，局部脚本有 14 份通过并保留原稿偏好，两份转人工。整份替换全部通过，其中 9 份保留原稿偏好。两项工单均为开发场景。

```sh
uv run --frozen copperloop repair report docs/evaluation/v40 --out runs/repair.html
```

## v1.3.1 · 三个家族具备配对来源

第二批完整记录含 32 个工程，不按效果更换项目。以下命令复核归档。

[第二批工程筛查](evaluation/v39/README.md)

```sh
uv run --frozen copperloop pool check docs/evaluation/v39
```

## v1.3.0 · 筛查独立工程来源

第一批 9 个工程中，2 个达到结构条件，4 个受阻，3 个留待核对。开发组没有通过项。

[九个上游工程](evaluation/v38/README.md) · [十道外部公开题](evaluation/external/README.md)

```sh
uv run --frozen copperloop intake check docs/evaluation/v38
```

## v1.2.0 · 复核一次工程变更

可先按[快速运行](zh.md#快速运行)查看归档，或直接做一次[原生提案、审批和恢复](evaluation/v37/README.md#从工单到审批的本地演示)。

[P01 与 K01 记录](evaluation/v37/README.md)

## v1.1.3 · 重新审查七次仿真异常

对 59 份模型交付和 12 份对照的配对审计，七次原始仿真异常均得到影子通过。正式成绩保持原值。第一条命令核对归档，后续命令对公开 T00 夹具做 KiCad 10 提交前检查。请使用新目录。

[配对审计](evaluation/v36/README.md)

```sh
uv run --frozen copperloop adjudicate check docs/evaluation/v36
```

**本地原生检查**需要 KiCad 10。

```sh
uv run --frozen copperloop workbench fixtures --out runs/dev-boards
uv run --frozen copperloop workbench preflight runs/dev-boards/clean --out runs/check-clean
```

## v1.1.2 · 提高输出预算是否能改善设计通过率？

同一批题重新执行 72 场。20k、40k、80k 输出上限下分别通过 8/24、15/24、18/24。80k 组只有三场实际输出超过 40k，无法据此推断内部推理量。详见 [H02 诊断](evaluation/v35/audit.json)与[前次异常](evaluation/v35/legacy.json)。

[实验档案](evaluation/v35/README.md)

```sh
uv run --frozen copperloop budget check docs/evaluation/v35 --lock docs/evaluation/v33/lock.json
uv run --frozen copperloop budget report docs/evaluation/v35 --lock docs/evaluation/v33/lock.json --out runs/budget.html
```

## v1.1.1 · H01 与 H02 首次多模型盲测

首次盲测中 H01 通过 5/12，H02 通过 3/12。两次仿真异常计入原始运行错误。四个模型共用同一工具权限和预算，参见[冻结计划](evaluation/v34/plan.json)。

[实验档案](evaluation/v34/README.md)

```sh
uv run --frozen copperloop cohort check docs/evaluation/v34 --lock docs/evaluation/v33/lock.json
uv run --frozen copperloop cohort report docs/evaluation/v34 --lock docs/evaluation/v33/lock.json --out runs/products.html
```

## v1.1.0 · 从需求到完整电路交付

T00 公开样例满足全部 63 个电气测点，固定方案通过 DRC 但有 54 个测点超限。这里回放[公开答案](evaluation/v33/demo-results.json)，H01 和 H02 只提供[校验承诺](evaluation/v33/lock.json)。

[公开样题和复现流程](evaluation/v33/README.md) · [原理图](evaluation/v33/demo/submission.kicad_sch) · [PCB](evaluation/v33/demo/submission.kicad_pcb) · [BOM](evaluation/v33/demo/bom.csv)

```sh
uv sync --locked
uv run --frozen copperloop blind dev --out runs/t00
uv run --frozen copperloop blind prompt runs/t00 > runs/t00-prompt.txt
uv run --frozen copperloop blind answer runs/t00 --out runs/t00-delivery < docs/evaluation/v33/demo/design.json
```

</details>

<details>
<summary>电路功能、失败归因与稳定的配对实验 · v1.0–1.1</summary>

- [开发集清单](evaluation/v20/README.md) · [公开输入策略](evaluation/v21/README.md) · [双口供电](evaluation/v23/README.md) · [指示器](evaluation/v19/README.md) · [批次采购](evaluation/v25/README.md) · [重复对照](evaluation/v24/README.md)
- [铜区去重](evaluation/v22/README.md) · [贴装公差](evaluation/v26/README.md) · [修订](evaluation/v28/README.md) · [数值审计](evaluation/v29/README.md) · [制造文件](evaluation/v30/README.md) · [产品判定](evaluation/v31/README.md) · [单项反例](evaluation/v32/README.md)

## v1.1 开发版 · 电路和控制程序能否共同完成任务

九个方案通过了模拟电路检查，其中两个满足控制器任务的全部要求。

[从空板设计](evaluation/v16/README.md) · [D05 早期压降等工况](evaluation/v17/README.md) · [W01 按键去抖](evaluation/v18/README.md)

```sh
uv run --frozen copperloop firmware report docs/evaluation/v18/controls --out runs/controller.html
```

## v1.1 开发版 · 从几何规则到电路功能

板图、原理图与 BOM 需要一致。用报告逐步检查决策、接口和交付。

[原创建模电路](evaluation/v12/README.md) · [Harbor 验证](evaluation/v13/README.md) · [四个真实开发工程](evaluation/v14/README.md) · [重跑方法与限制](evaluation/v15/README.md)

```sh
uv run --frozen copperloop inspect report docs/evaluation/v15/controls --out runs/receiver-sessions.html
```

## v1.1 开发版 · 从评测失败追溯到具体决策

按归档会话核查反馈与实际修改。报告会区分未运行、中断和已提交。

[故障归因与原生复算](evaluation/v11/README.md) · [ECO 反馈实验](eco/study/README.md)

开发集的 `eval audit-diff` 可逐项核对结果。旧版 `eval run --profile open` 采用单独协议。

```sh
out="$(mktemp -d)"
uv run --frozen copperloop eval diagnose docs/eco/study/summary.json --out "$out/eco"
uv run --frozen copperloop eval diagnose docs/evaluation/v1/h2.json --out "$out/h2"
echo "$out/eco/index.html"
```

## v1.0.0 · 同一块板，四种几何输入

同一修复题对照四种输入。36 场确定性对照共通过 23 场，只有七种不同路径。

[同题对照](evaluation/v1/README.md)

### 四模型 H2 实测

H2 实际观察到 13 场独立模型会话，其中 4 场通过，9 场达到输出上限。另有 35 场未运行。四个模型均通过预检，现有记录不足以进行排名。

[四模型 H2 记录](evaluation/v1/H2.md)

### 打开交互报告

以下命令不需要模型密钥或 KiCad。先看 `runs/paired.html` 中的确定性对照，再看 `runs/h2.html` 中的模型记录。

```sh
uv sync --locked
uv run copperloop eval check docs/evaluation/v1/controls.json
uv run copperloop eval report docs/evaluation/v1/controls.json --out runs/paired.html
uv run copperloop eval report docs/evaluation/v1/h2.json --out runs/h2.html
```

[![局部查图、工具调用和 H2 零缺口路线](evaluation/v1/dashboard.png)](evaluation/v1/README.md)

### 用 KiCad 独立复验

第一条命令联网获取固定版本公开工程，后续在已缓存工程上运行 KiCad 10.0.8。

[稳定版接口约定](evaluation/v1/CONTRACT.md)

```sh
uv run copperloop eval fetch
uv run copperloop eval replay docs/evaluation/v1/h2.json --out runs/h2-replay.html
uv run copperloop eval run --profile paired --out runs/new-study
```

</details>

<details>
<summary>地图表达与回流路径 · v0.8–0.9</summary>

`report` 可读取归档。原生求解和重放需要 KiCad 10 及相应的已缓存工程。命令中的 `bench fetch` 会联网。

## v0.9.3 · 几何输入与评分器审计

比较纠正障碍表达前后的地图，检查边界接触和评分器误判。

[审计说明](evaluation/v093/README.md)

[评分回归案例](../src/copperloop/evaluation/grader_cases.json) · [回流路径冻结计划](return-path/plan.json)

## v0.9.2 · 四模型回流路径评测

归档按 20k 输出上限记录各模型队列与中断。该批协议不同于后续产品预算实验。

[评测明细与用量](evaluation/v092/README.md)

```sh
uv run copperloop eval report docs/evaluation/v092/summary.json --out runs/20k-report.html
```

## v0.8.1 · 回流路径基线校准

八个已知布局上，网格求解与已记录的模型首答均为 8/8，直线基线为 1/8。

[设计与复现说明](return-path/calibration/README.md)

```sh
uv run copperloop return-path calibrate docs/return-path/summary.json
uv run copperloop return-path calibrate docs/return-path/summary.json --check docs/return-path/calibration/result.json
```

## v0.8.0 · 回流路径完整性

回流路径筛查只统计几何参考面。`edited.kicad_pcb` 表示另存的本地候选。可计费示例见[使用真实 DeepSeek](#使用真实-deepseek)。

[实验设计](return-path/README.md)

```sh
# 离线生成交互报告，无需模型或 KiCad
uv run copperloop return-path report docs/return-path/summary.json

# 以下使用 KiCad 10.x。重放 24 条走线不会重新调用模型
uv run copperloop return-path replay docs/return-path/summary.json
uv run copperloop return-path run
uv run copperloop return-path grade --case R01 --waypoints docs/return-path/example.json

# 也可以在导出的 before.kicad_pcb 副本上只改 CLK 线段，另存为 edited.kicad_pcb
uv run copperloop return-path export --case R01
uv run copperloop return-path grade --case R01 --board edited.kicad_pcb

# 首次获取校验过的上游板卡后，重放真实 ECO 工单
uv run copperloop bench fetch
uv run copperloop return-path transfer docs/eco/transverse/summary.json
```

</details>

<details>
<summary>多板迁移、历史起点和负面结果 · v0.7.7–0.7.27</summary>

`report` 可读取归档。原生求解和重放需要 KiCad 10 及相应的已缓存工程。命令中的 `bench fetch` 会联网。

## v0.7.27 · 根据夹具尺寸调整最后一次移动的步数

[实验设计](eco/transverse/README.md)

```sh
uv run copperloop eco report docs/eco/transverse/summary.json
uv run copperloop eco replay docs/eco/transverse/summary.json
uv run copperloop eco transverse --jobs 3
```

## v0.7.26 · 只改变长方形夹具的一条边

[实验设计](eco/aspect/README.md)

```sh
uv run copperloop eco report docs/eco/aspect/summary.json
uv run copperloop eco replay docs/eco/aspect/summary.json
uv run copperloop eco aspect --jobs 3
```

## v0.7.25 · 碰撞转移后，用最后一次提交等距转向

[实验设计](eco/redirect/README.md)

```sh
uv run copperloop eco report docs/eco/redirect/summary.json
uv run copperloop eco replay docs/eco/redirect/summary.json
uv run copperloop eco redirect --jobs 3
```

## v0.7.24 · 独立改变两个夹具的尺寸

[实验设计](eco/sizes/README.md)

```sh
uv run copperloop eco report docs/eco/sizes/summary.json
uv run copperloop eco replay docs/eco/sizes/summary.json
uv run copperloop eco sizes --jobs 3
```

## v0.7.23 · 单侧碰撞重复出现时，何时允许同步平移

[实验设计](eco/persistence/README.md)

```sh
uv run copperloop eco report docs/eco/persistence/summary.json
uv run copperloop eco replay docs/eco/persistence/summary.json
uv run copperloop eco persistence --jobs 3
```

## v0.7.22 · 双侧碰撞规则在新板上失效

[实验设计](eco/thermo/README.md)

```sh
uv run copperloop eco report docs/eco/thermo/summary.json
uv run copperloop eco replay docs/eco/thermo/summary.json
uv run copperloop eco thermo --jobs 3
```

## v0.7.21 · 多板并行校验

## v0.7.20 · 模型总选 Y，还是总选第二项？

[实验设计](eco/factorial/README.md)

```sh
uv run copperloop eco report docs/eco/factorial/summary.json
uv run copperloop eco replay docs/eco/factorial/summary.json
uv run copperloop eco factorial
```

## v0.7.19 · 同序波动和换序差异

[实验设计](eco/consistency/README.md)

```sh
uv run copperloop eco report docs/eco/consistency/summary.json
uv run copperloop eco replay docs/eco/consistency/summary.json
uv run copperloop eco consistency
```

## v0.7.18 · DeepSeek 匿名选择后续策略

[实验设计](eco/referee/README.md)

```sh
uv run copperloop eco report docs/eco/referee/summary.json
uv run copperloop eco replay docs/eco/referee/summary.json
uv run copperloop eco referee
```

## v0.7.17 · 根据双侧碰撞决定是否同步移动

[实验设计](eco/bilateral/README.md)

```sh
uv run copperloop eco report docs/eco/bilateral/summary.json
uv run copperloop eco replay docs/eco/bilateral/summary.json
uv run copperloop eco bilateral --jobs 3
```

## v0.7.16 · 重复碰撞后同步平移

[实验设计](eco/translate/README.md)

```sh
uv run copperloop eco report docs/eco/translate/summary.json
uv run copperloop eco replay docs/eco/translate/summary.json
uv run copperloop eco translate --jobs 3
```

## v0.7.15 · 第四块板暴露布局盲区

[实验设计](eco/holdout/README.md)

```sh
uv run copperloop eco report docs/eco/holdout/summary.json
uv run copperloop eco replay docs/eco/holdout/summary.json
uv run copperloop eco holdout --jobs 3
```

## v0.7.14 · 只移动一侧，两条通道都变长

[实验设计](eco/coupling/README.md)

```sh
uv run copperloop eco report docs/eco/coupling/summary.json
uv run copperloop eco replay docs/eco/coupling/summary.json
uv run copperloop eco coupling --jobs 3
```

## v0.7.13 · 保留布线顺序，跳出重复的线长结果

[实验设计](eco/recall/README.md)

```sh
uv run copperloop eco report docs/eco/recall/summary.json
uv run copperloop eco replay docs/eco/recall/summary.json
uv run copperloop eco recall --jobs 3
```

## v0.7.12 · 已探测的位置是否更可靠

[实验设计](eco/safeguard/README.md)

```sh
uv run copperloop eco report docs/eco/safeguard/summary.json
uv run copperloop eco replay docs/eco/safeguard/summary.json
uv run copperloop eco safeguard --jobs 3
```

## v0.7.11 · 保留能布通的方案，调整短通道

[实验设计](eco/refine/README.md)

```sh
uv run copperloop eco report docs/eco/refine/summary.json
uv run copperloop eco replay docs/eco/refine/summary.json
uv run copperloop eco refine --jobs 3
```

## v0.7.10 · 局部失败后何时换位置

[实验设计](eco/restart/README.md)

```sh
uv run copperloop eco report docs/eco/restart/summary.json
uv run copperloop eco replay docs/eco/restart/summary.json
uv run copperloop eco restart --jobs 3
```

## v0.7.9 · 连续碰撞后的下一格风险

[实验设计](eco/margin/README.md)

```sh
uv run copperloop eco report docs/eco/margin/summary.json
uv run copperloop eco replay docs/eco/margin/summary.json
uv run copperloop eco margin --jobs 3
```

## v0.7.8 · 六对候选全部冲突时如何继续

[对照设计](eco/recovery/README.md)

```sh
uv run copperloop eco report docs/eco/recovery/summary.json
uv run copperloop eco replay docs/eco/recovery/summary.json
uv run copperloop eco recover --jobs 3
```

## v0.7.7 · 固定 E10 策略，跨板验证接手效果

冻结 E10 策略后，用其他板检查迁移。重复起点仍属于同一个来源。

[跨板结果和复现说明](eco/transfer/README.md)

```sh
uv run copperloop eco report docs/eco/transfer/summary.json
uv run copperloop eco replay docs/eco/transfer/summary.json
```

</details>

<details>
<summary>ECO 决策、几何校验与求解器协作 · v0.7.0–0.7.6</summary>

`report` 可读取归档。原生求解和重放需要 KiCad 10 及相应的已缓存工程。命令中的 `bench fetch` 会联网。

## v0.7.6 · E10 的下一次尝试由谁决定？

在四次提交限制内比较自主改动和求解器协作。

[E10 工单](eco/paired/E10.md) · [实验设计和复现命令](eco/search/README.md)

```sh
# 无密钥生成交互报告
uv run copperloop eco report docs/eco/search/summary.json

# 需要 KiCad CLI 10，复验全部记录或单独运行纯求解器
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/search/summary.json
uv run copperloop eco cooperate --case E10
```

## v0.7.5 · 两个电阻、四条网络、四次机会

E10 同时移动两个电阻并处理四条网络。先试[公开工单](eco/paired/E10.md)，再查看测量。

[先独立做 E10](eco/paired/E10.md) · [评测设计与复现](eco/paired/README.md)

```sh
# 无密钥、无需 KiCad 即可查看存档
uv run copperloop eco report docs/eco/paired/summary.json

# 以下命令需要 KiCad CLI 10。依次下载工程、进入练习、复验全部物理结果
uv run copperloop bench fetch
uv run copperloop eco practice --case E10
uv run copperloop eco replay docs/eco/paired/summary.json
```

## v0.7.4 · 几何约束拦截与 Agent 自主纠错

比较自主调用、强制前置检查和提交拦截。

### 自主决策实验

各组独立采样，不能把组间差异直接解释为纠错效果。

[三组实验](eco/guard/README.md)

### 接手历史错误方案

按相同历史错误起点继续执行，区别于自主运行。

[完整设计与复现](eco/guard/README.md)

```sh
uv run copperloop eco report docs/eco/guard/summary.json
uv run copperloop eco report docs/eco/guard/repair/summary.json
```

## v0.7.3 · ECO 决策前的几何预检

[评测设计与复现](eco/preflight/README.md)

```sh
uv run copperloop eco report docs/eco/preflight/summary.json
```

## v0.7.2 · ECO Skill 与评分反馈消融实验

固定 Skill 和反馈条件，复核三块板的 144 场会话。下方仅生成报告、获取公开数据和重算记录。新模型实验另列。

[实验设计](eco/study/README.md) · [Skill 原文](../src/copperloop/eco/eco_skill.md)

```sh
uv run copperloop eco report docs/eco/study/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/study/summary.json
```

## v0.7.1 · DeepSeek 自主决定如何修改局部走线

在保留、局部重布和人工复核之间决策。新模型运行另列。

[实验方法](eco/agent/README.md)

```sh
uv run copperloop eco report docs/eco/agent/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/agent/summary.json
```

## v0.7.0 · 局部工程变更（ECO）任务集与独立评分器

`my-change.kicad_pcb` 表示你在新副本上修改的板图。

[评分规则与复现说明](eco/README.md)

```sh
uv run copperloop eco report docs/eco/summary.json
uv run copperloop bench fetch
uv run copperloop eco export --case E01
uv run copperloop eco grade --case E01 --board my-change.kicad_pcb
uv run copperloop eco verify
uv run copperloop eco replay docs/eco/summary.json
```

</details>

<details>
<summary>跨板布局与求解策略 · v0.6</summary>

`report` 可读取归档。原生求解和重放需要 KiCad 10 及相应的已缓存工程。命令中的 `bench fetch` 会联网。

## v0.6.5 · 策略置信度与保守回退

[实验方案](confidence/PROTOCOL.md) · [对照与重放说明](confidence/README.md)

`place solve --guard` 和下一节的 `place solve --select` 都是求解器策略选项。

```sh
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --guard
uv run python docs/confidence/guard_study.py --report docs/confidence/summary.json
```

## v0.6.4 · 自适应求解策略选择与预算分配

[实验协议](selection/PROTOCOL.md) · [复现说明](selection/README.md)

```sh
uv run python docs/selection/study.py --report docs/selection/summary.json
uv run copperloop bench fetch
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --select
uv run python docs/selection/study.py --replay docs/selection/summary.json
uv run python docs/selection/controls.py --replay docs/selection/controls.json
```

## v0.6.3 · 求解策略消融与跨板验证

[协议](ablation/PROTOCOL.md) · [复现指南](ablation/README.md)

```sh
uv run python docs/ablation/ablate.py --report docs/ablation/summary.json
uv run copperloop bench fetch
uv run python docs/ablation/ablate.py --replay docs/ablation/summary.json
```

## v0.6.2 · 布局失败后的诊断与回溯

[评测协议](recovery/PROTOCOL.md) · [结果与复现](recovery/README.md)

```sh
uv run python docs/recovery/experiment.py --report docs/recovery/summary.json
uv run copperloop bench fetch
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --recover
uv run python docs/recovery/experiment.py --replay docs/recovery/summary.json
```

## v0.6.1 · 自动出题与难度校准

从真实工程生成候选，冻结校准方法和重复起点的分组方式。

[预先固定的协议](calibration/PROTOCOL.md) · [使用与重放](calibration/README.md)

## v0.6.0 · 跨 PCB 泛化评测

[评测协议](generalization/PROTOCOL.md) · [完整数据与来源](generalization/README.md)

```sh
# 预览固定顺序，离线生成交互报告
uv run copperloop place study --cross-board
uv run copperloop place analyze docs/generalization/summary.json

# 下载校验工程后，使用 KiCad CLI 10 重放 64 次试验，另行核验 X1
uv run copperloop bench fetch
uv run copperloop place replay docs/generalization/summary.json
uv run python docs/generalization/check_x1.py
```

</details>

<details>
<summary>布线、元件布局和经验复用 · v0.5</summary>

`report` 可读取归档。原生求解和重放需要 KiCad 10 及相应的已缓存工程。命令中的 `bench fetch` 会联网。

## v0.5.9 · 自适应经验检索与负迁移抑制

[设计与局限](adaptive/README.md)

原生重放使用 `uv run copperloop place replay docs/adaptive/summary.json`，四个恢复用例使用 `uv run python docs/adaptive/recovery.py`。

```sh
uv run copperloop place study --adaptive --history docs/tradeoffs/summary.json
uv run copperloop place analyze docs/adaptive/summary.json
```

## v0.5.8 · Agent 经验复用策略的统计评测

[实验方案](study/PROTOCOL.md) · [评测方法和调用记录](study/README.md)

在缓存工程上运行 `uv run copperloop place replay docs/study/summary.json` 复验主实验。

```sh
uv run copperloop place study --history docs/tradeoffs/summary.json
uv run copperloop place analyze docs/study/summary.json
```

## v0.5.7 · 候选方案管理与跨目标复用

[评测方法](transfer/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop place transfer --history docs/tradeoffs/summary.json --case P13
uv run copperloop place replay docs/transfer/summary.json
```

## v0.5.6 · 多目标联合布局

[评测方法与补跑记录](tradeoffs/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/tradeoffs/summary.json
```

## v0.5.5 · 多元件联合布局

[方法与复现](joint/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/joint/summary.json
uv run copperloop place run --case P9 --mode adaptive
```

## v0.5.4 · Agent 与布局求解器协作

[对照与计分说明](cooperation/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/cooperation/summary.json
uv run copperloop place run --mode adaptive --case P5
```

## v0.5.3 · 元器件自动布局评测

先比较确定性布局，再通过实际布线验证结果。

[任务与计分方法](placement/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop place list
uv run copperloop place verify
uv run copperloop place run
uv run copperloop place replay docs/placement/summary.json
```

## v0.5.2 · 带业务约束的布线评测

[任务和评分方法](intent/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop intent list
uv run copperloop intent verify
uv run copperloop intent run
uv run copperloop intent replay docs/intent/summary.json
```

## v0.5.1 · 多网络竞争布线

[任务与评分方法](competition/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop compete verify
uv run copperloop compete run
uv run copperloop compete replay docs/competition/summary.json
```

## v0.5.0 · L1–L4 自动布线评测

[查看任务定义、评分公式和重放方法](routing/README.md)

```sh
uv run copperloop bench fetch
uv run copperloop route verify
uv run copperloop route replay docs/routing/deepseek.json
uv run copperloop route run --mode both
```

</details>

<details>
<summary>开放式布铜、真实板与合成回归 · v0.3–0.4</summary>

`report` 可读取归档。原生求解和重放需要 KiCad 10 及相应的已缓存工程。命令中的 `bench fetch` 会联网。

## v0.4 开放式规划

开放式规划器从 PCB 查询几何事实，自行选择矩形区域、板层和间距。联网获取输入后可本地重放。

[完整方法与限制](planning/README.md) · [上游工程与许可](real/README.md)

[案例](../src/copperloop/planning/cases.json) · [C11 工具轨迹](planning/op-01-tools.json) · [另一场工具轨迹](planning/op-02-tools.json) · [首批记录](planning/deepseek-initial.json) · [离线规划](planning/spatial.json)

```sh
uv run copperloop bench fetch
uv run copperloop plan --project stm32 --near C11 --min-area 48 --min-coverage 85 --max-area 90 --radius 7
uv run copperloop bench list --suite open
uv run copperloop bench verify --suite open
```

```sh
uv run copperloop bench verify --suite open --replay docs/planning/deepseek-initial.json --case op-01
uv run copperloop bench verify --suite open --replay docs/planning/deepseek-retry.json
uv run copperloop bench verify --suite open --replay docs/planning/spatial.json
```

## v0.3.1 真实工程评测

三份上游工程共 13 题，其中 12 题可行，另有一个反例。保留外部区域和原有连接。

[评分与上游许可](real/README.md)

[任务定义](../src/copperloop/real/cases.json) · [STM32F4](https://github.com/pms67/STM32F4-Reference-PCB) · [MIDI4MiSTer](https://github.com/KabukiFlux/MIDI4MiSTer) · [Caldera](https://github.com/christianselig/caldera-keyboard)

```sh
uv run copperloop bench list --suite real
uv run copperloop bench fetch
uv run copperloop bench verify --suite real
uv run copperloop bench run --suite real --strategy smallest
```

## v0.3 评测集

七种合成布局、15 道有解题和 3 个反例。63 个合法组合可以穷举，适合作为评分回归测试。

[完整评测方法](benchmark/README.md)

[合成任务定义](../src/copperloop/benchmark/cases.json) · [全部评分记录](benchmark/verification.json)

```sh
uv run copperloop bench list
uv run copperloop bench verify
uv run copperloop bench run --strategy fixed
uv run copperloop bench run --strategy density
```

</details>

## 使用真实 DeepSeek

**可选付费运行。** 以下示例会发送任务、工具定义、板级信息和测量结果。仅使用允许外发的板图。`--dsh` 读取本机 DeepSeek 凭据，去掉该参数须在环境中提供 `DEEPSEEK_API_KEY`。不要把密钥写进命令、报告或仓库。

<details>
<summary>付费示例 · 单题、批量实验和早期单板记录</summary>

**首次试用请优先选择单题。** 初始样板的 `--approve-sample` 与 `--board` 互斥。

旧版 `place run --mode hybrid --live --dsh` 和 `compete run --live --dsh` 同样会产生模型调用费用。

```sh
uv run copperloop run --dsh --layer auto --min-coverage 90 \
  --prompt "请优先在正面铺设 GND 铜区，距板边 1 mm，间距 0.3 mm，保持走线不变。实际覆盖率至少 90%。如果首选方案未达标，请根据评分反馈自行重新规划。"
```

**付费 · 回流路径 R08**

```sh
uv run copperloop return-path run --case R08 --dsh
```

**付费 · ECO 多组实验。完整运行 144 个会话**

```sh
uv run copperloop eco study --dsh --repeats 4 --jobs 4
```

**付费 · ECO 单题 E09**

```sh
uv run copperloop eco run --dsh --case E09
```

**付费 · 真实板局部布铜，限制过孔间距**

```sh
uv run copperloop plan --project caldera --near B1 --min-area 32 --min-coverage 50 \
  --protect-net RST --gap 0.35 --strategy feedback --dsh
```

**付费 · 真实板评测 rz-13**

```sh
uv run copperloop bench run --suite real --strategy feedback --dsh --case rz-13
```

**付费 · 合成板两道歧义题**

```sh
uv run copperloop bench run --strategy single --dsh --case cl-17 --case cl-18
uv run copperloop bench run --strategy feedback --dsh --case cl-17 --case cl-18
```

## v0.2 单板实测

三次实验都使用同一块内置样板、DeepSeek Flash 和 KiCad 10.0.8。每个场景各执行一次，
结果用于展示 Agent 在不同约束下的行为，样本量不足以估计模型成功率。

| 场景与实测记录 | 目标 | 首轮 | 第二轮 | 结果 |
| --- | ---: | --- | --- | --- |
| [允许换层，优先正面](example-result.json) | 90% | 正面 81.67% | 背面 96.48% | 通过 |
| [锁定正面，允许两档间距](clearance-result.json) | 80% | 0.65 mm，45.32% | 0.3 mm，81.67% | 通过 |
| [锁定正面和间距](locked-result.json) | 90% | 正面 81.67% | 无可用方案，停止 | 未通过 |

**以下两条命令也会发起付费模型请求。**

```sh
uv run copperloop run --dsh --approve-sample --layer F.Cu --clearance 0.65 \
  --allow-clearance 0.3 --min-coverage 80 \
  --prompt "锁定正面，为 GND 铺铜。先使用 0.65 mm 间距，距板边 1 mm，实际覆盖率至少 80%。若评分不达标，在允许范围内自行调整方案，保留走线。"

uv run copperloop run --dsh --approve-sample --layer F.Cu --min-coverage 90 \
  --prompt "请在正面按指定参数铺设 GND，覆盖率至少 90%，保持现有走线。不得改用背面或更改间距。若无法达标则保留失败结果。"
```

</details>

<details>
<summary>旧版单板入口的运行限制与开发测试</summary>

以下参数和退出码仅适用于单板 `run` 和 `demo`。

[Agent](../src/copperloop/agent.py) · [MCP](../src/copperloop/server.py) · [物理检查](../src/copperloop/board.py) · [执行循环](../src/copperloop/experiment.py) · [重放计时脚本](eco/audit/measure.py)

`--max-attempts` 允许 1 至 4 次有效尝试，默认 3 次。整个任务累计限制为 14 次模型请求、
12 次工具调用和 40,000 个模型报告的 Token。单次模型请求和单条 KiCad 命令的超时均为 60 秒。

完整运行后，`runs/` 下的独立目录包含 `result.json`、`trace.json`、离线 HTML 报告和最后一轮的
`after.kicad_pcb`。未达标的候选板也会保留。每个 `attempts/NN/` 目录保存本轮提案、审批、板文件、DRC 和评分。
耗时统计覆盖 Agent 执行和评分，扣除人工审批时间。工具记录不保存原始提示词、模型内部推理或 API 密钥。
分享报告前请核对其中的板级信息。

退出码 0 代表通过，1 代表实测未达标，2 代表拒绝审批、输入无效或执行异常。

使用 `run --board 文件名.kicad_pcb` 时，请选择可信的独立双层板。当前只支持单个矩形板框
（Edge.Cuts 上的 gr_rect）、有 GND 焊盘且尚无铜区的输入，只能新增一个矩形 GND 铜区。
实验不加载项目自定义设计规则或原理图，生产前仍需在原工程内复核。

运行 `uv run pytest -q -rs` 无需模型密钥。其中 12 个合成板集成用例需要 KiCad 10，另有一个真实板修复测试还需先运行 `bench fetch`。

</details>

公开源码采用 [MIT + NO CLAUDE（MITNC-1.0）](../LICENSE)，具体使用条件见许可文本。
