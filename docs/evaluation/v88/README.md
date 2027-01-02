# VP-AUX · 手柄状态识别的独立检查

[准入计划](PLAN.md) · [来源与证据摘要](study.json) · [原始测量](grid.json.gz) · [参与接口](../v87/README.md)

**27 / 512 个电阻组合在理想静态窗口模型下合格。** 典型反例为 2.23 kΩ 馈电、22 kΩ 下限上臂和 6.04 kΩ 上限上臂。全部杆位的稳态逻辑方向正确，但极端故障电流为 5.7073 mA，超过 5 mA。这个反例提醒评测需要同时核对触点电流。

## 准入边界

来自 [PCBA-Bench 公开快照的 VP-AUX-100](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)，公开数据作者 hhhhhhejia 等，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。根据客户条件重新整理局部模型与目录，原始任务从空工作区设计电源和尾灯整机。来源与复现记录不表示作者背书。未重新分发源包。此前[空与参考提交](../external/README.md)在本机分别为 0 和 1。冻结通用客户端后，仅读取公开参赛说明、三份客户与接口资料和十张目录表。用已有提交校验模板按 14 个文件的字节摘要锁定。没有读取参考解或评测程序，没有再次调用官方评分。

原任务要求输入保护、同步降压、双路供电、灯串驱动、温度降额、故障时序、接口与制造检查。这里提取手柄子系统，仅覆盖杆位、电源稳态范围与故障电流。候选比较器为目录中的 [TI LM393BDR](https://www.ti.com/lit/ds/symlink/lm393.pdf)，按 Rev AH 第 6 页取输入共模上界为供电减 2 V。各项比较额外扣除 15 mV 自设保护带。没有把保护带当作输入偏置、电压失调、开集电极输出、动态响应和装配容差的完整模型。所有电阻额外使用统一 100 mW 开发上限，未做热降额保证。

## 证据

- 供电 11.4 和 12.6 V，逻辑参考 4.75 和 5.25 V，七只电阻各按 ±1% 端点。松开 4465 / 4935 Ω，按下 950 / 1050 Ω，故障分别为开路、直接短接、10 Ω 桥接及独立 12 V 经 100 Ω 注入。每个选型有 4 × 128 × 8 = 4096 个工况。假设杆位经同一回路返回，接点电流以流出检测板为正，检查绝对值。
- [完整节点方程](../../../src/copperloop/leverlab/check.py)遍历 2,097,152 个工况。[独立计算](../../../src/copperloop/leverlab/model.py)分解输入等效源、参考分压和功耗。逐方案比较十个最差余量，单位依次为七项 mV、故障电流 µA、共模上界 mV、功耗 mW。六位小数后判定非负。27 个合格组合按馈电电阻分为 4.93 kΩ 九组、6.04 kΩ 十二组、10.7 和 11.5 kΩ 各三组。
- 固定五种反例或见证，各用 ngspice 44.2 测量全部 4096 个静态节点，按连接器、取样、上下参考电压及接点电流核对。两个受限容器得到相同记录，每批 102,400 个读数，量化后最大差小于 1 nV 或 1 nA。包括两组通过、一组电流单项失败、一组下限单项失败和一组多项失败。数值一致仅验证同一组假设下的求解与提取。

没有完成整机稳态、瞬态、实物、10 ms / 20 ms 时限和功能安全验证。仅供离线开发，不用于制板、接电或实际车辆。

## 复核

```sh
uv run --frozen copperloop leverlab check docs/evaluation/v88
uv run --frozen copperloop leverlab inspect docs/evaluation/v88 2230 22000 6040
uv run --frozen copperloop leverlab controls docs/evaluation/v88
```

在已准备上述[公开题缓存](../external/README.md)和[受控原生镜像](../v83/README.md)的本机，可另行重跑求解器。其他命令使用归档证据。

```sh
uv run --frozen python -m ci.leverlab fresh.json.gz
uv run --frozen copperloop leverlab compare docs/evaluation/v88 fresh.json.gz
```
