# 峰值在 65 V 内，稳压管就已得到验证吗？

[预定条件与追加实验](PLAN.md) · [端子与目录](catalog.json) · [结果](study.json) · [原始指纹及采样证据](envelopes.json.gz)

**没有。** 初版保护仿真在所有 80 种正脉冲下都没有越界，但稳压管的工作电流始终低于 4 mA 测试点。单独记录这个缺口后，追加两档偏置阻值。在同一套近似器件模型中，程序只将 1 kΩ 分支选作下一轮电源仿真的输入，保留热、能量和实物安全待核验项。这里不对车辆或产品安全作结论。

| 开发方案 | 共同 48 种正脉冲通过 | 全部正脉冲峰值 | 末段在本地电流窗口内 | 反接通过 |
|---|---:|---:|---:|---:|
| 仅整流 | 0 | 71.29 V | 不适用 | 未测 |
| 加跟随与缓冲 | 24 | 68.72 V | 不适用 | 未测 |
| 加稳压，4.7 kΩ | 48 | 62.85 V | 0 / 80 | 16 / 16 |
| 追加 1.4 kΩ | 48 | 63.17 V | 56 / 80 | 16 / 16 |
| 追加 1 kΩ | 48 | 63.35 V | 80 / 80 | 16 / 16 |
| 缺整流对照 | 未测 | — | 不适用 | 0 / 16 |

两批各 400 组、每批 4,472,880 个采样点完全重现。初始 208 组和事后追加的 192 组分别存档。共同条件为三档器件参数与 16 种线束和脉冲组合。每款钳位方案另有轻载和电容下降各 16 组，压力组间同时改变的参数见 [network.py](../../../src/copperloop/surgelab/network.py)，不能把联合变化归因到单个元件。反向缺整流对照超出了器件适用范围，仅作负控。相同产品和模型的重复条件不计作独立产品。

## 判定与独立校验

- 用 DC 工作点模拟已带载的系统，54 V 上升到 72 V 后回落。正向峰值不高于 65 V。负载简化为 6 W 或 3 W，低于 20 V 时转成电阻，若正脉冲进入该段就标记无效。100 ms 后 VIN 与原基线比较。未检验转换器恢复。反向从零电压开始，在 −54 V 到达 10 ms 后逐点检查，1 kΩ 组最低 −0.0414 V，最大绝对电流 0.05 mA。
- 重新读取时序，检查激励覆盖、线束电压与电流、开关支路、稳压支路和等效负载。按全时段积分输入功率与耗散、存储能的差，最大累计残差 8.06 µJ。额外的 15 µJ 是计算审计阈值。压缩归档只留极值、事件附近与均匀抽取的采样点，不能脱离原始记录重新积分能量。
- [Vishay BZX85](https://www.vishay.com/docs/85607/bzx85.pdf) 第 2 页将工作点、测试脉宽与引线散热条件写在不同列及脚注。56 V 型号在 4 mA 给出 52–60 V。以线性动态阻抗和温漂构造假设。4–19 mA 仅用于脉冲末 0.25 ms 的诊断，19 mA 有指定 10 ms 与引线温度条件，**不能由此认定 12 ms 也允许**。1 kΩ 组末段 5.35–17.03 mA，稳压管峰值 0.912 W，积分最高 11.14 mJ。该结果没有解决热与脉冲能力的验证。
- [Littelfuse IXTH75N10L2](https://www.littelfuse.com/assetdocs/littelfuse-discrete-mosfets-ixt-75n10-datasheet?assetguid=ea051e16-aaa9-4983-a975-8d0c07325d72) 第 1–2 页给出 100 V、±20 V、门限、寄生电容及指定 SOA 点。本轮用分段导通近似，低电流跨导属于假设，未导入厂家模型。1 kΩ 组功率管最高 4.58 W，正脉冲期间最高 36.38 mJ。没有实板壳温与完整热阻链，不能外推安全工作区。
- [Vishay 1N4007](https://www.vishay.com/docs/88503/1n4001.pdf) 提供指定条件下的 5/50 µA 反向数据。[PR01](https://www.vishay.com/docs/28729/pr010203.pdf) 泄放电阻功耗需结合环境温度。D4 以 12 V 附近的行为式表示。门极电容偏压、器件离散性及寄生均有限。缺少电源启动、大电流实物、热、EMC 与双轨和灯的联合验证。数值只能用于公开开发任务的模型审计。

## 重放

```sh
uv run --frozen copperloop surgelab check docs/evaluation/v95
uv run --frozen copperloop surgelab inspect docs/evaluation/v95 304
uv run --frozen pytest tests/test_surgelab.py
```

check 重建网表、摘要和抽样证据。持有本地授权快照与锁定镜像时，用 `uv run --frozen python -m ci.surgelab NEW` 重新执行整批，再用 `uv run --frozen copperloop surgelab raw docs/evaluation/v95 NEW` 从原始波形复核。原有分批记录使用 `raw docs/evaluation/v95 PRIMARY --extension FOLLOWUP`。参赛者目录来自 [PCBA-Bench](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，本地摘取端子与封装并增加假设及测试。
