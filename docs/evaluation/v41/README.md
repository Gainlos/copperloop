# v1.4.1 · 在公开 KiCad 工程上验证滤波支路变更

**原板 4.7 µF 在这份新工单下响应过慢。** 同封装的 8 个料号中，3 个满足指定的电气条件，覆盖 1.5 µF 与 1.8 µF 两档。用本地选择器导出 1.8 µF 版本后，独立验收通过。结论限于这个无源支路和规定的仿真条件。零个物料已获采购批准。

[公开开发板和原作者](https://github.com/sametgokmen/ppg-pulse-sensor/tree/10972f26e397df76ddcf0cfcb2ffcd6cd7496e81) · [工单假设](PLAN.md) · [器件资料](components.md) · [选型方法](participant.md) · [逐项结果](summary.json) · [原生记录一](measurements.json) · [原生记录二](repeat.json)

## 如何判断结果

保持板上接口、原有连接和其他所有对象不变，只调整 C5 并同步原理图、PCB 和一行变更 BOM。在 KiCad 10.0.8 中重新执行 ERC、补铜、保存、DRC 和图板一致性检查，对比器件、封装、引脚集合、原板对象与警告明细。各份工程都保留上游 58 条 ERC 和 37 条 DRC 警告，未出现新的违规。单改图或板、清单错配、修改既有铜线或工程规则、缺少原声明和夹带文件的七项对照均被拦截。

独立读取保存工程中的 R8、R11、C5 和相关八个引脚。规定输入为 0–3.3 V，PWM 为 20 kHz、50% 占空比。分别测阶跃达到最终输出 95% 的时间和稳态纹波，检查增益和峰值电流。每档覆盖 32 个离散端点。每轮 7 组不同电容值、224 个工况。每个工况各测一次阶跃和一次 PWM。相同电容值共享仿真之前须核对电路与板图上下文一致。两次完整运行的测量记录逐字节一致。

| 标称容量 | 最慢 t95（ms） | 最大纹波（mVpp） | 未达到的工单要求 |
|---|---:|---:|---|
| 0.47 µF | 3.409 | 11.080 | 纹波 |
| 1 µF | 7.253 | 5.208 | 纹波 |
| 1.5 µF | 10.879 | 3.472 | 全部通过 |
| 1.8 µF | 13.055 | 2.893 | 全部通过 |
| 2.2 µF | 15.956 | 2.367 | 建立时间 |
| 3.3 µF | 23.934 | 1.578 | 建立时间 |
| 4.7 µF | 34.087 | 1.108 | 建立时间 |

原件未标明具体厂家料号。表中 4.7 µF 仅作为原电路的同容量对照。门槛为 t95 不超过 15 ms，纹波不超过 3.6 mVpp。其余两项在所有档上均通过。

## 选择器与判断边界

保留原容量和选最小电容两条基线都未通过。[确定性策略](../../../src/copperloop/filterbench/participant.py)只读取公开参数和器件表。先计算两项时域约束的交集，排除制造商不建议用于新设计的物料，再比较最不利工况下两项指标占各自上限的比例。两款 1.8 µF 候选在模型下等价，按料号字典序选择 C0805C185J4RACTU。这些基线从已测对照中查表，不额外增加样本数。前期调试已知可行区间，未进行模型盲测。

这是从 [v39 的六份合格开发工程](../v39/README.md)中选出的一项回归任务。同一个工程选择 8 个料号并不等于完成 8 个产品。如果只要求从 8 件中不放回随机抽 4 件，其中至少 1 件满足仿真条件的概率为 92.86%。这个比例只衡量候选覆盖，不能证明能选中并正确交付。因此下一阶段需要测量独立扩展电路、布局与走线、既有行为保留和故障响应。

模型将标称容量的 80%–120% 视为综合变化区间，未推定真实材料在偏压和温度下的保证值。未确认供货、生命周期、装配适配性和下游整机性能。原板未按本工单设计，其初始失效不代表上游缺陷。

## 本地复验

前两条命令只复核归档与选择策略，无需 Docker、上游工程或模型密钥。

```sh
uv run --frozen copperloop filter check docs/evaluation/v41
uv run --frozen copperloop filter select docs/evaluation/v41
```

仅在本机按固定 Git 提交获取上游九个文件。保留原作者声明和许可，导出到全新目录。可用 `--mpn` 指定资料表中的型号。工程副本仅供本地审查。

```sh
uv run --frozen copperloop filter sources docs/evaluation/v41 --fetch
uv run --frozen copperloop filter export docs/evaluation/v41 --out runs/sns07-copy
uv run --frozen copperloop filter verify docs/evaluation/v41 runs/sns07-copy \
  --image copperloop-kicad --out runs/sns07-grade
```

原生验收要求本地已准备好具有 KiCad 10.0.8 与 ngspice 44.2 的 Linux amd64 镜像。命令不拉取镜像。逐次只将核过的资料副本与代码以只读方式提供给非特权无网络容器。要重新测量整套开发对照，使用下列两次独立执行。测量目录不能重复使用。

```sh
for pass in 1 2; do
  uv run --frozen copperloop filter screen docs/evaluation/v41 \
    --image copperloop-kicad --out "runs/filter-$pass"
done
uv run --frozen copperloop filter compare docs/evaluation/v41 runs/filter-1 runs/filter-2
```
