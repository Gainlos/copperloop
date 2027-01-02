# 多组和弦共用一张键表

[任务与六个对照](PLAN.md) · [逐单结果](summary.json) · [独立无解复核](../../../src/copperloop/ensemble/proof.py) · [预定计划](../CHORD.md)

**先检查能否同时解码，再按线长下界选稿。** M1 至 M3 中，固定接线上的逐组检查都找到了单独通过的方案，但三份交付在联合使用时全部发生读数冲突。M1 的实际提案中，K0、K1、K4 与 K1、K3、K4 都读作 001001111。固定接线同时验收可以拦截这些方案，但这组任务里八次都需要重新设计。面对其他需求，保持接线也可能有解，测试保留了一个正例。

每批 8 单，6 张可行、2 张无解。四个允许改动接线的联合方法都正确交付 6 单并另给 2 份无解证明。总成本只计这六张可行单。每格为 1.27 mm，过孔额外计 18 格。同一份提交在不同策略下按各自预算记账，完全相同的硬件只运行一次原生测量。

| 联合策略 | 布线次数 | 走线长度合计 | 过孔合计 | 二极管合计 | 成本合计 |
|---|---:|---:|---:|---:|---:|
| 取逻辑首解 | 6 | 4453.89 mm | 3 | 9 | 3561 |
| 按下界只布一份 | 6 | 4116.07 mm | 2 | 9 | 3277 |
| 按下界取前六份 | 36 | 4069.08 mm | 0 | 9 | 3204 |
| 前六种不同电气接法 | 36 | 4098.29 mm | 1 | 9 | 3245 |

只布一份时用线长下界筛选，6/6 单都优于取逻辑首解。增加到每单六次布线，另有 5 单改善，1 单持平，总成本下降 2.23%。该改善要多 30 次布线。强制使用不同电气接法在相同六次预算下 0 胜、3 平、3 负。行列重编号可能不改变理想逻辑，却影响接线长度和过孔。本次没有穷尽所有几何实现，不能声称达到物理最优。

## 从约束到完整工程

M5 的五个修饰对为 01、02、03、12、45。共 77 种动作，至少需要两颗管。只有 24 个不同逻辑代表，展开行列顺序和转置后有 1,728 组标号设计。前六策略交付 695.96 mm、零过孔的面板，成本 548，比最少器件数下的无障碍线长下界 528 多 20 格。下界是把双层投影到无障碍平面，逐网计算最多四个端点的最短正交树长再相加。每个四端网络考虑三种二叉配对，将两轴各自的子树投影长度和间距求和。工单 M6 是 M5 的机械键位重排，两者不算不同产品。

无解复核针对 M7 与 M8。解算器根据矩形第三键形成的额外路径筛选硬件。独立程序按行列分组去重，通过六个结点的有向路径重新计算读数。每单需要覆盖 5,040 类布局，每类 46 种没有反向管的配置，共 231,840 项，代表 16,692,480 套带标号硬件。另 42,456,960 套含反向管，单按该键已不能与空闲区分。无解仅表示不满足两管上限、九位静态数字识别与固定矩阵的约束。

每批共 48 个决策，按接线与二极管去重后生成 69 份实际布线，最终测量 21 个不同工程。两批的[选稿记录](setup.json.gz)、[无解证据](proofs.json.gz)、[原生读数](measurements.json.gz)分别完全相同。按内容只保存一份压缩数据，[清单](results.lock)逐批记录解压内容的指纹。确认终稿以后，沿用[九键物理规程](../v69/README.md)运行 KiCad 与 ngspice，重建铜连接、极性、两端点的每种按键电压并独立读表。每个入选工程使用自身的共享头文件。重复测量不增加样本量。这些是有意挑选的开发案例，没有新增模型调用、实测设备或跨板证明。

## 运行

```sh
uv run --frozen copperloop ensemble check docs/evaluation/v70
uv run --frozen copperloop ensemble report docs/evaluation/v70 --out multi.html
uv run --frozen copperloop ensemble inspect docs/evaluation/v70 M5 --arm shortlist
uv run --frozen copperloop ensemble export docs/evaluation/v70 M5 --out panel-m5
uv run --frozen copperloop ensemble verify docs/evaluation/v70 M5 panel-m5
uv run --frozen copperloop ensemble evidence docs/evaluation/v70 M7 --out conflicts.json
uv run --frozen copperloop ensemble compile docs/evaluation/v70
uv run --frozen copperloop ensemble drill docs/evaluation/v70 --out runs/new-joint
```

前六条只读归档证据或导出新副本。compile 使用本机 cc 对已交付的 24 份模板解码器执行 12,312 次检查。drill 需要指定的本地 Linux 镜像，重新求解、布线和运行物理验收。所有方法都为确定性程序。下一步对独立提交开放工具与目录接口。
