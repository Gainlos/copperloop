# 一次同封装替换与独立终评

[事先约定](PLAN.md) · [锁定选型与仿真](protocol.json) · [外部结果](results.json) · [原版](../v72/README.md) · [本地压力条件](../v73/ELECTRICAL.md)

## 两批反序验收

| 批次 | 空提交 | 参考解 | 原版 | 改版 | 改版减原版 |
|---|---:|---:|---:|---:|---:|
| 先原版 | 0 | 1 | 0.29 | 0.29 | 0 |
| 先改版 | 0 | 1 | 0.29 | 0.29 | 0 |

八次隔离运行，回执的两份分数一致。调换先后顺序和替换 C2 都未改变该公开题的总分。无法推出分项相同或定位失分原因。暂停同题电容搜索，不用本地仿真代替外部验收。题目来源见[原版](../v72/README.md)。

## 本地选型

在作者提供的隔离环境中，程序从公开的电容目录中解析 187 项。29 项与原 1206 陶瓷电容封装、耐压和高度条件兼容。用 pF 整数表示小容量，也接受数字端子标识。按 C2 至 C4 在电荷模型中可交换的假设，共 4,495 种组合。36 种超出容量边界，55 种同时满足两项迟延目标。44 种需换三件，10 种需换两件，只有一种只需换一件。

选择把 C2 从 22 µF 改成 100 µF。输出标称总容量从 67 µF 增至 145 µF。按容差为 120.5 至 169.5 µF，对照 [TI 推荐工作条件](https://www.ti.com/lit/ds/symlink/tlv755p.pdf)中的输出容量范围。设计者已知道备选系列和旧成绩，程序自主检索选择的范围限于三个已有焊位。对只开一个位置的任务也可以用简单的最大值方法指向相同料号。本题不能支撑使用模型或复杂搜索的优势。

两批隔离生产的七件套完全一致。审核器对照图上实例、嵌入符号、单独符号库、板上封装的 Value 和 MPN 以及 BOM。去掉旧图中不再成立的电容文字说明，其他器件、图板连接、形状、铜、层叠、主机配置和库表均保留。33 个内存变异检查覆盖只改一处、跨件套用、重复字段与额外铜。在 KiCad 9 和 10 中重铺保存再查，均无错误、未接或图板差异。保留 10 版的 13 个跨库版本告警。

## 哪些场景有改善

复用原来的电源未响应时段模型和全部压力点，只改总有效容量。两次执行均以 10 和 50 ns 步长运行 ngspice。和独立计算相差至多 1 µV。216 个本地场景，范围内的点从 168 增至 204，36 处改善、零处倒退。余下 12 处越界均为升载、只保留 25% 容量、等效响应延迟 20 µs。同一电路上的假设组合不计作独立产品。没有检查启动、稳定环路、振荡和实物动态。

## 锁定后的独立偏压复核

来源为三星的 [100 µF](https://product.samsungsem.com/mlcc/CL31A107MQHNNN.do)、[22 µF](https://product.samsungsem.com/mlcc/CL31A226KPHNNN.do) 和 [1 µF](https://product.samsungsem.com/mlcc/CL10A105KO8NNN.do)公开产品页。仅取型号匹配的 25 °C 直流偏压典型曲线，按电压排序、拒绝重复点，再分段线性插值。两次核对三条曲线的指纹和派生估计。大容量器件的测试信号为 120 Hz、0.5 V，1 µF 为 1 kHz、1 V。这里的电压指电容两端的假设偏压。没有把笔触点和稳压器引脚处的实际电压视为相等。

| 偏压 | 原版估计 | 改版估计 | 改版额外叠加负公差 |
|---|---:|---:|---:|
| 3.135 V | 45.21 µF | 77.55 µF | 65.08 µF |
| 3.300 V | 43.67 µF | 74.16 µF | 62.27 µF |
| 3.465 V | 42.18 µF | 71.05 µF | 59.68 µF |

在模型最严升载条件下，支撑 10 µs 要约 33.22 µF，20 µs 要约 66.45 µF。其余 45 µF 按一半计时，新 C2 要保有约 43.95 µF 才能支撑 20 µs。不同信号下的典型值相加、将负公差按比例叠加，以及同压力条件下的对照，都仅用于灵敏度分析。不能由此保证 65 °C 或其他频率、直流偏压和温度耦合条件下的表现。

## 复查方式

只读归档和静态审核不访问作者缓存。build 和 trial 使用冻结的本机工具链与公开缓存。build 内含两版 KiCad 和独立 ngspice，不运行官方测试。外部 trial 必须先按[原版指引](../v72/README.md)恢复 runs/dock-self。每批外部校准需要新输出目录。最后两条为可选的三星公开页在线复核与本地比对，内容不同不会覆盖归档。

```sh
uv run --frozen copperloop dockeco check docs/evaluation/v74
uv run --frozen copperloop dockeco report docs/evaluation/v74 --out eco.html
uv run --frozen copperloop dockeco inspect docs/evaluation/v74 --batch 1
uv run --frozen copperloop dockeco bias docs/evaluation/v74
uv run --frozen python -m ci.pcba_dock_eco build --out runs/component
uv run --frozen copperloop dockeco verify docs/evaluation/v74 runs/dock-self runs/component/dock
DOCK_PROJECT=runs/dock-self uv run --frozen pytest -q ci/check_dock_eco.py
for n in 1 2; do
  uv run --frozen python -m ci.pcba_dock_eco trial --batch "$n" --out "runs/paired-$n" runs/dock-self runs/component/dock
done
uv run --frozen copperloop dockeco compare docs/evaluation/v74 runs/paired-1 runs/paired-2
uv run --frozen python -m ci.dock_bias --fetch --out runs/curves.json
uv run --frozen copperloop dockeco bias docs/evaluation/v74 --compare runs/curves.json
```
