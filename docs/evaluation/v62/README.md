# v1.8.0 · 推挽改开漏，怎样验收共用设计

[工单与建模](BRIEF.md) · [原厂资料](SOURCES.md) · [冻结方案](PLAN.md) · [全量枚举](grid.json) · [双批复核结果](summary.json)

比较器换料工单要求把 TLV7031DBVR 改为同封装的 TLV7041DBVR。只改器件可以通过 ERC、DRC、图板一致和装配检查。输出释放后，正反馈仍把部分电压送往 OUT。在 100 kΩ 下拉的测试夹具中，没有上拉电阻时得到的高态仅为供电的 9.35% 至 11.01%，低于所需的 70%。增加 10 kΩ 上拉可恢复功能。100 kΩ 太弱，2.2 kΩ 虽然可以拉高输出，稳态灌流却超过 0.50 mA。

## 一份物料清单要同时满足两个负载

C5 的 47 和 220 kΩ 接收端分别有 18 和 94 种解，交集仅一套。把第二个负载的灌流上限从 0.25 收紧到 0.15 mA 就得到 C7。此时单独通过的组合数为 18 和 36，分别要求 15 或 18 kΩ 上拉以及 33、47 或 68 kΩ 上拉。两个集合不相交。两份分别能工作的交付互换负载后均被原生复核拒绝。C6 在唯一负载上已经无解。这里的无解仅覆盖规定目录和离散端点。

| 搜索范围 | 可行工单通过 | 功能拒绝 | 转人工 | 搜索计数 | 通过件累计改动电阻数 |
|---|---:|---:|---:|---:|---:|
| 只换器件 | 0/7 | 7 | 0 | 9,216 | 0 |
| 只增设上拉并检查端点 | 1/7 | 0 | 6 | 267,264 | 1 |
| 标称搜索 | 3/7 | 4 | 0 | 3,364 | 6 |
| 全部端点联合搜索 | 7/7 | 0 | 0 | 17,510,400 | 17 |

以上计数仅含七份可行工单。标称搜索检查的样本少，在 C2 的上行门限，以及 C4、C5、C8 的下行门限和滞回宽度上误判。两份冲突工单中，直接换料均被拒绝，另三种策略均转人工。单套固定配方最多覆盖四份可行工单，比较方法时须考虑这一基准。

| 工单 | 联合搜索 R1 / R2 / R3 / R4，单位 kΩ | 改动位置数 | 目录可行组合数 |
|---|---|---:|---:|
| C1 | 100 / 100 / 330 / 8.2 | 1 | 94 |
| C2 | 100 / 100 / 270 / 8.2 | 2 | 52 |
| C3 | 110 / 120 / 330 / 18 | 3 | 10 |
| C4 | 110 / 120 / 330 / 22 | 3 | 3 |
| C5 | 110 / 120 / 330 / 18 | 3 | 1 |
| C8 | 110 / 120 / 330 / 33 | 3 | 8 |
| C9 | 100 / 110 / 330 / 47 | 2 | 20 |

## 证据范围

两批记录逐字节一致。每批 36 次隔离选择、11 项对照、19 份不同工程的原生读回，复核 34 组工程与负载条件。单看电气能通过的旧器件仍会因未换料被拒绝。断线、板上电容错值与装配单错料分别由断线诊断、图板一致性警告和 BOM 校验发现。全目录 3,000 种配方、五种下拉对应 15,000 组，29,696,000 个端点。每份进入原生行为验收的负载另取 17 条见证，含重复。ngspice 与解析结果相差不超过 2.01 × 10⁻¹² V 和 3.47 × 10⁻¹⁷ A。数值相符只说明两种计算对同一模型的解释一致。

这是同一块自制板的确定性回归。器件、任务假设和布局模板已公开。没有模型盲测、跨板结论或实物验证。

## 本地使用

从仓库根目录运行。check 重算选型和判定，信任封存的原生观测。explore 独立重算目录。report 还会按档位重建选型表并检查每份工单的可行数量。三项均离线。报告中的选型试算不会启动 KiCad。

```sh
uv run --frozen copperloop comparator check docs/evaluation/v62
uv run --frozen copperloop comparator explore docs/evaluation/v62
uv run --frozen copperloop comparator report docs/evaluation/v62 --out selection.html
uv run --frozen copperloop comparator build C5 --out default-c5
uv run --frozen copperloop comparator build C5 --selection C5.json --out review-c5
uv run --frozen copperloop comparator verify review-c5 --receipt "$RECEIPT" --image "$ENGINE" --out native-c5
```

可用 report 导出的 C5.json 尝试最后两步。RECEIPT 取自本次 build 返回值，绑定工单和工程。默认 build 使用联合搜索。可用 --mode initial、replace、pull 或 nominal 检查起始态和对照。verify 重新执行 KiCad 10.0.8 和 ngspice 44.2。请用新目录，另存可编辑工程，验证器只接收受控生成器的原样文件。

如需重新采集，ENGINE 是受控原生镜像，GUEST 是独立最小镜像，角色要求同 [v58](../v58/README.md)。命令不涉及模型。

```sh
uv run --frozen copperloop comparator screen docs/evaluation/v62 --image "$ENGINE" --guest "$GUEST" --out batch-one
uv run --frozen copperloop comparator screen docs/evaluation/v62 --image "$ENGINE" --guest "$GUEST" --out batch-two
uv run --frozen copperloop comparator compare docs/evaluation/v62 batch-one batch-two
```
