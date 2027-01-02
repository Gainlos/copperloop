# 两条轨同时带载，峰值在哪一档越界？

[协议](PLAN.md) · [器件与引脚](catalog.json) · [选型、负例与重算记录](study.json) · [54,000 个窗口](windows.json.gz)

49.9 kΩ 反馈下臂在高端压力条件有 6 个组合超过 12.6 V。51 kΩ 的两种接法在当前模型均通过。先按通过工况数，再按 12 V 轨距上下限的最小余量排序，选择 51 kΩ 与 2.2 nF。最薄余量约 162 mV，仍有 **4 / 30** 组的个别周期未达到 20 mV 注入诊断值。两种时间步均保留最差值。没有用新条件回调已冻结灯控参数。

| 下臂 | 纹波电容 | 两步长都通过 | 稳态范围 (V) | 最小注入上升 (mV) | 每周期均达 12 / 20 mV 的工况数 |
|---:|---:|---:|---:|---:|---:|
| 49.9 kΩ | 3.3 nF | 24 / 30 | 11.760–12.628 | 8.29 | 26 / 0 |
| 49.9 kΩ | 2.2 nF | 24 / 30 | 11.790–12.675 | 16.08 | 30 / 26 |
| 51 kΩ | 3.3 nF | 30 / 30 | 11.532–12.385 | 8.67 | 26 / 1 |
| 51 kΩ | 2.2 nF | 30 / 30 | 11.562–12.430 | 16.55 | 30 / 26 |

## 原理与范围

- 采用 [LM5164](https://www.ti.com/lit/ds/symlink/lm5164.pdf) 的固定导通时间、零电流停止和反馈谷值近似。求解电感、输出电容、注入网络两个电容、线性稳压器与灯电感。手册中的通用 20 mV 建议和具体应用例低端 12 mV 单独使用。表中是每次导通期间测得的反馈上升，不能独立证明稳定性。电感取 [MSS1246T-683](https://www.coilcraft.com/en-us/products/power/shielded-inductors/ferrite-drum/mss-mos/mss1246t/mss1246t-683/) 的 68 µH 及 186 mΩ 等效串联电阻。
- [前级](../v95/README.md) 提供固定 6 W 静态工作点，源电阻 2.5 Ω。电池 36、45、54 V。预置已带电状态。灯控沿用[联合选型](../v92/README.md)的标称设定与固定迟滞，导通时从 12 V 取电，关断后续流。总负载包含显式 150/50 mA 和辅助电路的估计电流。未模拟反向灌电、软启动、全部寄生、真实控制器延迟或电池脉冲下的双向动态耦合。
- [TPS7A24](https://www.ti.com/lit/ds/symlink/tps7a24.pdf) 使用电流受限的跨导近似，5 V 模型范围 4.886–5.086 V。按手册标准板热阻 167.8°C/W 与最高推荐结温 125°C 粗算，选中方案最差 100 µs 窗口平均耗散约 0.407 W，对应环境温度上限估算约 56.7°C。实际板温、负载分布和热阻未测。传感器局部 90°C 并不等于环境 90°C。不能据此判断实物热性能或车辆安全。

## 证据分级

1. 120 个组合各用 10 ns 和 5 ns 计算，独立编译重复两批。每份保存 225 个 100 µs 窗口。预热 1 ms，2 ms 切至制动，保留到 22.5 ms。两步长失败分类一致，稳态电压边界最大差 11.58 mV 以内。二阶中点法下累计储能与独立端口积分的最大差小于 0.096 µJ。样本是同一产品的条件变化。高、低与低容量分组同时改变多个元件。
2. 两批独立 ngspice 44.2 回放使用 45 V、8 V 串和标称元件，施加相同的开关电压与辅助负载，重新求解电感、稳压输出和注入网络。比较 80 µs 窗口内的 8,000 个时刻，四种方案的 12 V 最大差在 1.22 µV 内。这项核验不覆盖开关决策。删除一次导通后差值约 372 mV，评分器拒绝。另将反馈下臂增大 25%，12 V 降到约 9.85 V，灯光均值仍合格。
3. [C11 内核](../../../src/copperloop/railbench/switching.c)和前述条件保存在包内。仅打开文档不执行代码。跨编译器、CPU 及数值库的位级一致性尚未验证。

```sh
uv run --frozen copperloop railbench check docs/evaluation/v96
uv run --frozen copperloop railbench repeat docs/evaluation/v96
uv run --frozen copperloop railbench inspect docs/evaluation/v96 180
uv run --frozen pytest tests/test_railbench.py
```

check 复算归档。repeat 需本机 C11 编译器，重跑全部时间窗和错阻负控。具备授权快照与锁定容器时，先用 `uv run --frozen python -m ci.railbench NEW` 重跑独立求解器，再用 `uv run --frozen copperloop railbench raw docs/evaluation/v96 NEW` 核对波形。封装、料号和引脚来自 [PCBA-Bench](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench) 公开材料，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 摘取，本地建立模型。
