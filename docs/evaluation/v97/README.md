# VP-AUX-100 · 一块可重新生成的双层开发板

[预先记录的设计](PLAN.md)把 [v89 手柄](../v89/README.md)、[v92 灯](../v92/README.md)、[v95 保护](../v95/README.md)和 [v96 供电](../v96/README.md)连成一张图。程序从已封存元件和连接表出发，按人工指定位置创建原理图、符号库、两层板和项目规则，在 0.1 mm 网格上寻路，生成 54 个采购项、40 个不同料号和 6 个无采购行的探针。86.5 × 51.5 mm，26 个网络，140 个引脚。开发者设置功能区、位置、调试并选择了下述改动。没有模型独立盲测。

## 复核后的一次改动

首次试布发现 R22 与 L2、Q1 与 C7 相交，L1 资料字段不一致，U2.2 回流无法接出。调整位置和资料字段，先接 U2.2，再走信号。原版本身已通过 DRC。查看背面发现 CTRL 与灯驱动开关节点的投影交叉，追加一轮工程对照。在 SW、SWL、BST 走线反面为寻路器设置 0.58 mm 半径的虚拟障碍，加上原有净距及半线宽，不写入 PCB。两组只有 PCB 内容不同，图和 BOM 保持不变。对照在首次几何观测后设计，不能作为独立假设检验。

| 同板两次重建各自一致 | 原版 | 带避让的交付版 |
|---|---:|---:|
| 全板线段 / 过孔 | 278 / 53 | 284 / 55 |
| 线段总长 mm | 676.873578 | 676.865966 |
| 三条受检线下方无地铜的中心线长度 mm | 5.178462 | 0 |
| 三条线的跨面异网中心线交点 | 3 | 0 |

每条受检线长度不变。[投影复核](../../../src/copperloop/veloboard/shadow.py)针对 KiCad 9 已重铺的背面地铜，仅量取线段，不含焊盘、过孔及完整换流回路。没有测量寄生、EMI、阻抗或电流承载能力。过孔增加 2 个，保留在报告中。

## 验证与边界

两种布局各独立构建两批。每批均以 KiCad 9.0.8 和 10.0.8 重新铺铜、检查 ERC、DRC、未连接和图板一致性，均为零错误。每次核对 XML 的全部端点，并检查 9 层 Gerber 和 Excellon 的导出。9 版没有警告，10 版有 47 个封装库版本差异警告。手工移除 LED_K 的走线，两个版本都检出两处未连接。另有 11 个文件、规则、BOM、错件、端序、探针和图纸等语义负例均被独立回读拒绝。U5 有四个锡膏开窗和一个阻焊开窗，不计入电气端点。[TI 固定输出稳压器](https://www.ti.com/lit/ds/symlink/tps7a24.pdf)第 4 脚按手册接地。

这里检验交付结构与几何。故障电流、热、反接、脉冲、启动和开关控制仍有子模型假设与未决项。禁止用于车辆、生产或实物安全结论。器件属性和安装要求摘自 [PCBA-Bench 公开任务](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench) 的参赛者材料，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 归属，铜线及原理图由本地程序生成。不附题库或参考实现。

## 复现

```sh
uv run --frozen copperloop veloboard check docs/evaluation/v97
uv run --frozen copperloop veloboard inspect docs/evaluation/v97 --arm baseline
uv run --frozen pytest -q tests/test_veloboard*.py
```

check 核对封存记录、上游选择和程序摘要，不启动 KiCad。具备已授权的公开快照和固定版本镜像时，用以下命令全新生成、验证和比较。原版在第一条命令加 `--baseline`，其余加 `--arm baseline`。

```sh
uv run --frozen python -m ci.veloboard NEW
uv run --frozen copperloop veloboard compare docs/evaluation/v97 NEW
uv run --frozen copperloop veloboard verify docs/evaluation/v97 NEW/project
uv run --frozen copperloop veloboard controls docs/evaluation/v97 NEW/project
```
