# 比较器选型依据与建模范围

本开发工单用两个真实订货号区分输出结构。器件的引脚、驱动方式和参考焊盘有原厂资料依据。工单的供电条件、负载、容差组合与验收阈值由 CopperLoop 指定。

| 核对项 | 资料和使用方式 |
|---|---|
| 订货号 | TI [TLV7031DBVR](https://www.ti.com/product/TLV7031/part-details/TLV7031DBVR) 为推挽，[TLV7041DBVR](https://www.ti.com/product/TLV7041/part-details/TLV7041DBVR) 为开漏。两者都是单通道 SOT-23-5，采用 DBV 引脚排列。 |
| 端子 | [SLVSE13J，表 4-1](https://www.ti.com/lit/ds/symlink/tlv7031.pdf#page=3) 的标准排列从 1 到 5 依次为输出、负电源、同相输入、反相输入和正电源。S、L 变体脚序不同。 |
| 焊盘 | [DBV0005A 参考图第 2 页](https://www.ti.com/lit/pdf/MPDS018T#page=2) 每个焊盘宽高为 1.10 × 0.60 mm。两列中心距 2.60 mm，同列相邻脚距 0.95 mm。库与板中均用自建几何。 |
| 工作范围 | [数据表第 6 页](https://www.ti.com/lit/ds/symlink/tlv7031.pdf#page=6) 的推荐工作范围包括本题 3.3 V ±5%。[第 8 页单路特性](https://www.ti.com/lit/ds/symlink/tlv7031.pdf#page=8)列出的失调 ±8 mV 和滞回 2、7、17 mV 有供电和共模条件，滞回行还指定 25°C。电流驱动及开漏泄漏有各自测试条件。不能直接将表值当作本题全工况保证。 |
| 外围电路 | [反相滞回示例](https://www.ti.com/lit/ds/symlink/tlv7031.pdf#page=19)与[电源旁路建议](https://www.ti.com/lit/ds/symlink/tlv7031.pdf#page=30)提供连接背景。正反馈、电阻档位、最大旁路走线长度和工单门限由本题指定。 |

电路采用自定义有限状态模型。导通等效电阻、偏流、漏电端点及其独立组合均为开发压力条件。本题偏流刻意取 ±2 nA，远大于数据表的 2 pA 典型值。仿真仅在稳定供电、理想慢变化和小信号模型假设下交叉检查开关状态与稳态电平。没有使用厂商晶体管模型，也没有评估启动、响应速度、峰值电流、噪声、温漂、连续容差空间、批量生产或实物安全。
