# 两路信号能否共用一个读口

[器件与工况](BRIEF.md) · [事前规则](PLAN.md) · [两轮复核汇总](summary.json) · [电气搜索空间](ATLAS.md)

**普通工装下可用的设计，换到长夹具时可能无法在 95 µs 内稳定。** 沿用旧方案时两版 PCB 均通过物理检查，B 版的采样残差上界约为 0.00360，高于 0.002，实际角点也出现超限。重新选型后，按夹具中位负载先选电路和联合规划都解决了这道题。联合规划增加了约 4.9% 的逻辑搜索量，换来 10 mm 的跨版本新增走线总长减少，以及 0.231 个百分点的最差相对余量提升。

## 看一次设计

在仓库根目录按顺序执行。报告和工程的输出路径必须尚不存在，复核步骤不需要模型密钥或 KiCad。

```sh
uv run --frozen copperloop multiplex check docs/evaluation/v58
uv run --frozen copperloop multiplex report docs/evaluation/v58 --out twin.html
uv run --frozen copperloop multiplex export docs/evaluation/v58 shared/joint --out TwinMonitor
uv run --frozen copperloop multiplex atlas docs/evaluation/v58 > space.json
```

打开 twin.html，选择“双版共用”，先切换“沿用旧方案”的 A 版和 B 版，再比较“按中位负载选型”和“联合规划”。查看电平、原理图和 PCB 时可同时核对七项指标。电平图标记本工况中点，实际交付的固定阈值列于图下。下方工位表仅按电气判据重新筛查，未对每个格点逐一运行 KiCad。

在 KiCad 10 中打开 A 或 B 子目录的 carrier.kicad_pro。目录还包含原理图、板、局部库、monitor-bom.csv 增量物料表及 decoder.json 固定分档阈值。导出只还原归档提交文件，不触发引擎。需要新鲜证据时，使用同版本可信的本地 Linux 镜像。请在 KiCad 写入个人状态文件之前运行，文件清单或内容有差异时命令会拒绝启动。

```sh
uv run --frozen copperloop multiplex verify docs/evaluation/v58 shared/joint TwinMonitor --image "$NATIVE_IMAGE" --out fresh.json
```

verify 分别核对每份档案与原生新测记录。重现一个失败也可得到 unchanged，务必另看 statuses。仅支持本次受控样例，不能用于审核任意上传工程。要复跑完整批次，参考[隔离环境](../v50/README.md)，用 lineage build 的 image 字段设置 GUEST_IMAGE。两个本地镜像角色必须不同。

```sh
uv run --frozen copperloop lineage build --image "$NATIVE_IMAGE"
uv run --frozen copperloop multiplex screen docs/evaluation/v58 --image "$NATIVE_IMAGE" --guest "$GUEST_IMAGE" --out first
uv run --frozen copperloop multiplex screen docs/evaluation/v58 --image "$NATIVE_IMAGE" --guest "$GUEST_IMAGE" --out second
uv run --frozen copperloop multiplex compare docs/evaluation/v58 first second
```

## 交付与拒答

| 策略 | 常规 | 上端留量 | 限流 | 双版共用 | 冲突对照 |
|---|---|---|---|---|---|
| 直接迁移 | 通过 | 电气失败 | 电气失败 | B 失败 | 交付失败 |
| 零附加负载选型 | 通过 | 通过 | 通过 | B 失败 | 无候选 |
| 中位负载选型 | 通过 | 通过 | 通过 | 两版通过 | 无候选 |
| 联合规划 | 通过 | 通过 | 通过 | 两版通过 | 无候选 |

| 双版共用 | A / B 工位 | 电路及 R3 / R4 / R5 / C1，kΩ 和 pF | 两版最小余量 | 新增走线总长 | 逻辑工作量 |
|---|---|---|---:|---:|---:|
| 直接迁移 | 1 / 1 | 串联 56 / 120 / 33 / 150 | −79.973% | 48.75 mm | 0 |
| 零附加负载选型 | 1 / 1 | 串联 56 / 120 / 33 / 150 | −79.973% | 48.75 mm | 301,700 |
| 中位负载选型 | 10 / 1 | 串联 100 / 220 / 12 / 100 | 1.146% | 93.75 mm | 301,700 |
| 联合规划 | 8 / 1 | 串联 39 / 82 / 56 / 100 | 1.377% | 83.75 mm | 316,450 |

两次从新容器独立执行，[首次](measurements.json)与[重复](repeat.json)的完整记录相同。每批包含 20 次策略决策。可行工单 16 次中通过 12 次，电气失败 4 次。冲突对照的 4 次中有 3 次拒答、1 次失败。冲突有独立物理上界证明，参与者返回的无候选本身不构成证明。没有预算耗尽、运行异常或未决提交。工作量上限每次一百万，计数口径见计划。

同一工况与文件只验收一次。含 12 项校准在内，每批 25 个原生工件，其中 4 个在物理阶段被拒，另外 21 个共检验 43,008 个角点，选取 210 组极值用 ngspice 44.2 做直流和瞬态复核。校准含两个拓扑的远近工位正例、断线、旧值变化、漏装、空改、错误阈值和三种电气反例。校准全部符合预期。

独立宿主从 KiCad 10.0.8 重存的设计回读端点、元件值、位置和布线，按夹具版本推导附加电容。离线 check 重算搜索、文件身份、节点和阈值，核对归档仿真观测与评分，仍依赖记录的原生读取。重新执行引擎请用 verify 或 screen。任一校准项失配将阻断计分，重复结果变化的工单单列争议。

这组开发实验只有一块自建载板。两种拓扑、固定布线、预选元件格点和已知工装模型限制了设计自由度。夹具差异来自探索后选择的开发设置。结果不能证明模型能力、跨板泛化、整机可制造性、连续空间全局最优或实物安全。每批提交由隔离的确定性程序产生，没有调用大模型。
