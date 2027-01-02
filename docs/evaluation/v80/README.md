# 第 12 帧的旧电压

[整机计划](../HUB.md) · [事前约定](PLAN.md) · [程序](../../../src/copperloop/hub/hub.c) · [刺激和输出约束](../../../src/copperloop/hub/vectors.py) · [归档](records.json)

这是公开 DW-HUB-200 升级题的自有控制器开发回归，未提交官方评分，也未调用大模型。按每帧 50 µs 模拟。4 A 场景中助手电源 AUX 断开，扫描器待重新协商，新端口可在 AUX 恢复后先恢复。协商期间接通高压的第 12 帧仍能读到先前的 20 V。原程序在下达接通命令的同一帧就报告 ready。修订程序等待下一次采样，并同时要求输出处于指定电压范围和 PG 有效。回放第 13 帧才报 ready。帧号从零起算。

| 输入完全相同 | 场景 | 失败帧 | 两种指令集输出不同的帧 | ARM 代码字节 |
|---|---:|---:|---:|---:|
| 修订前 | 29 | 1 / 2,884 | 0 | 1,360 |
| 修订后 | 29 | 0 / 2,884 | 0 | 1,372 |

使用原发行镜像内的 GCC 和 Arm GNU 14.2.1 将同一 C11 源码分别编译为 x86-64 与 Cortex-M0+ Thumb 软浮点。最初试图直接运行临时二进制时因 noexec 失败，未产生控制器读数。保留隔离限制，两种指令均交给 Unicorn 2.1.0 模拟，每次调用上限 4,096 条。交叉检查完整 48 字节输出。两批独立容器的记录分别相同，归档各存一份和两个摘要。x86-64 负控分别取消预算、双断时长、确认时限、接通后采样、计数回绕、扫描器优先级、短路偏置检测、写入去重、控制输出和写入地址校验。10 种均命中，恢复旧采样行为可逐帧复现修订前输出。任何一个场景都不能当作新的产品。

## 可重放入口

从仓库根目录执行。前三条不用 Docker，最后两条需要本地已有的公开快照与固定发行镜像。

```sh
uv run --frozen copperloop hub check docs/evaluation/v80
uv run --frozen copperloop hub inspect docs/evaluation/v80 scanner-rearm --period earlier
uv run --frozen copperloop hub inspect docs/evaluation/v80 physical-clear --mode sense
uv run --frozen python -m ci.pcba_hub runs/new-hub.json
uv run --frozen copperloop hub compare docs/evaluation/v80 runs/new-hub.json
```

## 范围和假设

- 只解释给定的数字接口，3 ms 这一帧仍接受按时的确认。邮件序号与请求序号单调递增，一次运行从清零内存开始，软复位保留故障。ADC 用名义 3.30 V，板上原分压比和 [STM32G071 数据手册](https://www.st.com/resource/en/datasheet/stm32g071cb.pdf)的管脚排列。AUX 判定组合电压和 [TPS2116 的 ST](https://www.ti.com/lit/ds/symlink/tps2116.pdf)。新接口使用 PB13、PB14、PB2 的控制、故障与弱偏置检测，交由下一步图板验收。
- 第二路复位要求物理偏置证据，第一路保留原故障脚判据。原故障脚恢复无法独立排除持续短路。模拟输入没有真实负载动态，无法从本结果推出过流值、漏电、热、模拟建立时间、USB 合规性或实物安全。无板级初始化、启动向量、硬件中断或实时性结论。独立数字规则只覆盖声明的部分输出。
- 资料来自 [hhhhhhejia/PCBA-Bench 公开快照](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。hub.h 按接口重排字段声明，保留原许可与归属。程序逻辑、刺激与检查为独立实现。题面、原工程、原版测试与官方参考交付不随归档分发。
