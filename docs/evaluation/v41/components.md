# SNS07 · C5 同封装电容的厂商依据

**开发夹具的标称区间内有 1.5 µF 和 1.8 µF 两档。** 1.5 µF 的 TDK 型号标记 NRND。两款 1.8 µF 的 KEMET 器件均有原厂逐型号规格书和直流偏压仿真曲线。DigiKey 标为 Active，原厂规格书未声明生命周期。若入选条件要求厂商明确确认非 NRND，两款仍待核实。

[机器清单](components.json) · 公开资料核对日期为 2027-01-02。只用于一阶 RC 代理。未测量实物，也未核验库存、供货、采购资格或装配适配性。

## 规格与证据

各行均为 X7R、EIA 0805（公制 2012）陶瓷片式电容。标称外形均为 2.00 × 1.25 × 1.25 mm。尺寸公差见机器清单。型号链接指向制造商规格，状态单独列出。

| 料号与厂商规格 | 标称值 | 标称容差 | 额定直流电压 | 生命周期证据 | 偏压依据 |
|---|---:|---:|---:|---|---|
| [TDK C2012X7R1E474K125AA](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C2012X7R1E474K125AA) | 0.47 µF | ±10% | 25 V | TDK Production | 同料号曲线未核实 |
| [TDK C2012X7R1E105K125AB](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C2012X7R1E105K125AB) | 1 µF | ±10% | 25 V | TDK Production | [原厂参考曲线](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c2012x7r1e105k125ab.pdf#page=1) |
| [TDK C2012X7R1E155K125AC](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C2012X7R1E155K125AC) | 1.5 µF | ±10% | 25 V | TDK Production (NRND) | [原厂参考曲线](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c2012x7r1e155k125ac.pdf#page=1) |
| [KEMET C0805C185K4RACTU](https://search.kemet.com/component-documentation/download/specsheet/C0805C185K4RACTU#page=1) | 1.8 µF | ±10% | 16 V | 厂商未确认 · [DigiKey Active](https://www.digikey.com/en/products/detail/kemet/C0805C185K4RACTU/1090928) | [原厂仿真曲线](https://search.kemet.com/component-documentation/download/specsheet/C0805C185K4RACTU#page=2) |
| [KEMET C0805C185J4RACTU](https://search.kemet.com/component-documentation/download/specsheet/C0805C185J4RACTU#page=1) | 1.8 µF | ±5% | 16 V | 厂商未确认 · [DigiKey Active](https://www.digikey.com/en/products/detail/kemet/C0805C185J4RACTU/18194032) | [原厂仿真曲线](https://search.kemet.com/component-documentation/download/specsheet/C0805C185J4RACTU#page=2) |
| [TDK C2012X7R1E225K125AB](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C2012X7R1E225K125AB) | 2.2 µF | ±10% | 25 V | TDK Production | [原厂参考曲线](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c2012x7r1e225k125ab.pdf#page=1) |
| [TDK C2012X7R1E335K125AB](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C2012X7R1E335K125AB) | 3.3 µF | ±10% | 25 V | TDK Production (NRND) | [原厂参考曲线](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c2012x7r1e335k125ab.pdf#page=1) |
| [TDK C2012X7R1E475K125AB](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C2012X7R1E475K125AB) | 4.7 µF | ±10% | 25 V | TDK Production | [原厂参考曲线](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c2012x7r1e475k125ab.pdf#page=1) |

TDK 的 Production 及 Production (NRND) 取自产品页，1.5 µF 型号依据该页的索引摘录。NRND 表示不建议用于新设计。KEMET 的 16 V、两档容差及 1 kHz、1.0 Vrms 标称测试条件取自各自规格书第 1 页。[系列选型表第 5 页](https://content.kemet.com/datasheets/KEM_C1002_X7R_SMD.pdf#page=5)补充了容量代码 185 和容差档位。两条分销商状态来自产品页索引摘录，只作补充，未计作厂商背书。PDF 可能按访问日期重新生成，清单中的哈希只标记本次读取的版本。

## 直流偏压与代理范围

1. **目录规格。** 容差对应指定测量条件。额定直流电压、X7R 温度特性及标称容差各自描述不同条件，没有资料将它们合并为 SNS07 运行时的有效电容保证区间。
2. **偏压证据。** [TDK 对直流偏压的说明](https://product.tdk.com/en/contact/faq/capacitors-0096.html)指出，Class II 陶瓷电容在直流偏压下的有效容量会变化。表内五张 TDK 图仅供参考。0.47 µF 的精确料号曲线未核实，未借用其他系列的图。两款 KEMET 规格书第 2 页有直流偏压图，第 4 页限定 K-SIM 结果的适用范围。图上低压区没有可直接用作最坏情况约束的保证值。
3. **电路与假设。** [开发工程 SNS07](https://github.com/sametgokmen/ppg-pulse-sensor/tree/10972f26e397df76ddcf0cfcb2ffcd6cd7496e81)列出 C5 原值 4.7 µF、0805 封装、R8 为 10 kΩ、R11 为 2.49 kΩ、J1.3 为 +3V3、J1.2 为 LED_PWM。C5 未给出原厂料号。[原生回读](measurements.json)核对了 C5 和 R11 另一端接地。0–3.3 V、20 kHz、50% 占空比均来自开发夹具。仅凭电源标记无法证明 PWM 实际电平。
4. **偏压所在节点。** 若驱动理想、负载高阻且电阻取标称值，R8 与 R11 并联等效约 1.994 kΩ。高电平长期保持时 CTRL 约为 3.3 × 2.49 / 12.49 = 0.658 V。50% 占空比稳态下的电压均值约 0.329 V。二者是推算量。不能把 3.3 V 电源或均值直接当作全工况下的电容偏压。
5. **仿真窗口。** 前期开发分析得到的[标称值窗口](PLAN.md) 约为 1.446745–2.068231 µF，计算已包含一次 0.8–1.2 的综合有效容量因子。比较标称值时不再重复乘厂家标称容差。此因子仅代表实验假设。若以后取得厂商联合边界，应另行定义工况并重新计算。两款 1.8 µF 在本代理中共享同一标称值，不能据此声称其中一款更优。

未从曲线反推单点有效电容。所有有效电容和厂商联合保证区间在机器清单中均置空。
