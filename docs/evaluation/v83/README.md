# 一帧落在检测窗口里，足以证明短路解除吗？

[复评与计划](../COUPLING.md) · [约定](PLAN.md) · [输入与摘要](study.json) · [波形](probes.json.gz) · [独立方程](../../../src/copperloop/biaslab/analytic.py)

**只能说明该帧的分压满足门限。** 在 4.75 V、150 µA 假设泄漏的组合，稳态分压偏低。正常关断时 6 个组合会短暂进入窗口，随后跌出。若从 1 Ω 故障稳态突然开路，同样 6 个组合在 25 ms 的观察期内始终无法进入。实际控制器还需要先前锁断、故障脚、服务配置、合同、写入地址与序号均符合条件，本步未给出恢复命令。

| 理想初始条件 | 5 ms 大于 0.5 V | 5 ms 允许恢复电压 | 25 ms 允许恢复电压 | 曾进入后又跌出 |
|---|---:|---:|---:|---:|
| 从 5.25 V 关断 | 12 / 36 | 22 / 36 | 30 / 36 | 6 / 36 |
| 短路已解除 | 0 / 36 | 28 / 36 | 30 / 36 | 0 / 36 |
| 持续 1 Ω 短路 | 0 / 36 | 0 / 36 | 0 / 36 | 0 / 36 |

12 个关断超时都来自额外 2 µF。零附加和 0.5 µF 在当前模型里均达到 5 ms 门限。例 0 的 5 ms 输出为 0.302255 V，例 2 只改变附加电容，达到 1.055857 V。例 6 首次在 2.45 ms 进入窗口，例 42 直接解除短路后始终没有进入。额外电容与泄漏是压力用例，题面没有规定这些具体数字。不能把这些结果视为[公开评分](../v82/README.md)的扣分解释。

## 检查的内容

- 由两次保存的 12 文件工程读取 C20、R30–R37 与检测支路端点，要求原生 XML 与 PCB 连接摘要相同。比较器按 [TLV3012B](https://www.ti.com/lit/ds/symlink/tlv3012.pdf) 的名义 1.242 V 参考，采用理想分压阈值。SYS5 取 4.75 或 5.25 V，C20 取 1 或 1.2 µF。恒流泄漏取 0、50、150 µA。只模拟高侧开关已经断开的被动电路，省略传输延迟、实际负载的非线性、偏置误差、导通损耗和故障锁断时序。5 ms 从电气关断瞬间计时。
- ngspice 44.2 在独立受限容器内跑 108 个工况，每 50 µs 输出 4 路电压，共 500 帧。10 µs 和 5 µs 两个最大步长下均与独立单极点公式核对。每组 216,000 个标量，最大误差分别 71.001 和 18.129 µV，步长间最大差 53 µV，没有翻转判定。两批独立归档一致。各组只算同一产品上的开发压力工况。
- 另外建立五个物理参数反例，用 10 MΩ 近似开路，1 Ω 近似短接。在完整工况和反例上都保存仿真结果。再把持续短路时的下限比较器极性翻转，检验其误判。开路、错线等变体均为单独的仿真输入，未改原工程。公开工程归属和限制见[交付说明](../v81/README.md)。

## 复查

```sh
uv run --frozen copperloop biaslab check docs/evaluation/v83
uv run --frozen copperloop biaslab matrix docs/evaluation/v83
uv run --frozen copperloop biaslab inspect docs/evaluation/v83 6 --step-us 5
uv run --frozen copperloop biaslab controls docs/evaluation/v83
uv run --frozen python -m ci.hub_bias runs/my-hub/project runs/new-bias.json.gz
uv run --frozen copperloop biaslab compare docs/evaluation/v83 runs/new-bias.json.gz
```

前四条为离线读数。重算需要 v81 同一工程、公开环境缓存与固定镜像。回放记录不包含原工程、官方评分程序或参考文件。
