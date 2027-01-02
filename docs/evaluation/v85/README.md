# 什么情况下值得换第二颗电阻？

[范围](PLAN.md) · [条件、余量和文件摘要](study.json) · [生成器](../../../src/copperloop/servicebench/revision.py) · [独立复核](../../../src/copperloop/servicebench/referee.py)

同一台[公开扩展坞的开发方案](../v81/README.md)，只改六处指定电阻中的零至两处。每处八个可选阻值含现值，故有 1 + 6 × 7 + 15 × 49 = 778 种配置。**B02 要同时降低供电偏置电流并加快恢复判定**。将 R30 提至 36.5 kΩ 减小了供电电流，却使欠压更突出。把 R35 降到 590 Ω 才能在 500 µs 内识别解除。剩余短路检测余量仅约 0.068 mV，已扣除题设的 5 mV 假定保护带。这个例子说明最省件与最抗扰是不同目标。

| 工单 | 原始越界项 | 可行数 | 最少改动或最小冲突集，电阻单位 Ω |
|---|---|---:|---|
| B01 | 无 | 49 | 保留 |
| B02 | recover / feed | 1 | R30 36500，R35 590 |
| B03 | recover | 10 | R35 1000 |
| B04 | recover | 0 | shed + recover |
| B05 | shed / recover | 1 | R31 590，R35 2490 |
| B06 | recover | 23 | R35 1000 或 2490 |
| B07 | recover / feed | 0 | recover + feed |
| B08 | 无 | 49 | 保留 |
| B09 | recover | 9 | R35 2490 |
| B10 | recover | 1 | R34 15000，R35 590 |
| B11 | shed / recover | 0 | shed + recover |
| B12 | shed | 1 | R30 10000，R31 590 |

## 口径与证据

- 六轴电阻按 ±1% 极端值，两个 10 kΩ 感测电阻也按 ±1%。理想参考源各取 1.223、1.260 V，C20 取 1.2 µF 加附加载荷。四个分压电阻的上、下界按独立极端组合。供电取 4.75 与 5.25 V。条件和保护带均为自设压力参数，不代表数据手册保证。原项目库存用原 BOM 的八种料号作身份锚点，允许重复使用，不模拟数量短缺。
- shed 要求理想开关从 5.25 V 断开后 5 ms 内降至 500 mV。recover 从 **0 V** 充电并承受工单给定的最大恒流泄漏，负稳态按零钳位。这里比[上一阶段](../v83/README.md)从 1 Ω 短路稳态释放更保守。ceiling 检查关断后无泄漏的最高静态感测电压。short 检查持续 1 Ω 的稳态拒绝，active 检查 4.75 V 导通稳态。后四项均扣除工单的保护带。feed 限制供电电阻短路电流，bleed 限制导通时放电电阻电流，reference 限制各参考分压支路为 105 µA。前五项用 mV，后三项用 µA，保留六位小数后要求非负。未建模滞回、传播时延、真实开关和负载非线性。
- 1,296 组开发条件中，36 组保留，86 组改一件，206 组改两件，968 组超出范围。按最小可行方案集合分为 35 类。在看到网格后选择上表，专门包含多解、冲突与保留。不能推断故障发生率或产品泛化。同一工单所有最少方案都接受。仅在无解时接受一组数量最小且足以覆盖 778 个配置的冲突条件。拒绝无理由弃答、无效修改、过度改动。
- 在选中工单上逐一比较并联导纳批算和标量戴维南等效解。9,336 个方案共 74,688 项有符号余量，要求数值误差 ≤ 0.00000101 且符号判定一致。两套公式依赖相同的理想模型。无解结论仅对该模型、目标和有限库存成立。每行 coverage 是完整改动与余量表的摘要。
- **实际落盘**共七个不同版本，含原样一个。每份 12 文件，除指定 Value、MPN、Datasheet、符号库引用及 BOM 身份外，工程结构保持。读回更改和料号，比对原库、逐项对照不变部分及全文件。KiCad 9.0.8 与 10.0.8 都重填铜区，重新核查 83 件、270 引脚、ERC、DRC、图板一致、15 Gerber 和 1 Excellon。两版均零开路与图板差异，警告计数同上一步。9 版没有错误，10 版保留 USB-C 的 8 个孔距错误且指纹相同。没有实物验证或外部重评分，禁止用来生产。

## 复核

```sh
uv run --frozen copperloop servicebench check docs/evaluation/v85
uv run --frozen copperloop servicebench calibrate docs/evaluation/v85
uv run --frozen copperloop servicebench inspect docs/evaluation/v85 B02
uv run --frozen copperloop servicebench grade docs/evaluation/v85 B02 '{"parts":{"R35":590,"R30":36500}}'
uv run --frozen copperloop servicebench grade docs/evaluation/v85 B07 '{"review":["recover","feed"]}'
```

check 只重算选中工单并信任锁定的原生成绩。calibrate 重跑开发网格。grade 仅审单个 JSON 决策。重建原生成绩须准备[上游工程及离线容器](../v81/README.md)，由仓库根目录执行。下列 compare 同时核对持久化工程和新记录。工程派生副本只留本地。

```sh
uv run --frozen python -m ci.servicebench_native "$PROJECT" "$NEW_DIRECTORY"
uv run --frozen copperloop servicebench compare docs/evaluation/v85 "$NEW_DIRECTORY"
```
