# 第二批工程筛查 · v1.3.1

**32 个项目中，6 个开发项目和 7 个留出候选通过结构检查。** 这给电源、传感接口和数字控制器三个家族提供了设计功能题的起点。每个工程在相互独立的容器内执行两次，保存后的 PCB 字节指纹、检查计数、连接和器件指纹在两轮之间完全相同。其余 19 个工程未达到准入标准。本轮没有未决结果，也没有任何已通过功能验收的新题。

| 家族 | 开发通过 | 留出通过 | 两组均有结构合格的工程 |
|---|---:|---:|---|
| 电源 | 2/4 | 3/4 | 是 |
| 传感接口 | 3/4 | 1/4 | 是 |
| 数字控制器 | 1/4 | 1/4 | 是 |
| 指示与显示 | 0/4 | 2/4 | 否 |

19 份受阻项目中，14 份有原理图与板图一致性问题，11 份有 DRC 问题，9 份有 ERC 问题，6 份有器件对应问题，4 份有多引脚网络差异，1 份有断连。这些类别会重叠。原生检查采用 KiCad 10.0.8，项目状态受工具版本和外部库影响。普通 ERC 和 DRC 警告保留在[逐项结果](summary.json)，通过结构检查也可能带有警告。

## 证据范围

[首轮](../v38/README.md)没有得到可用的开发工程。第二批独立保留同一套检查条件，在获取设计前按[预先登记的规则](PLAN.md)对四个家族的公开仓库分组。没有将首轮候补重新命名为本轮开发项目。逐一检查了两批的仓库所有者、主 PCB 和原理图 Git 对象，以及每轮能读取的器件和引脚连接指纹。没有发现完全匹配项。这些检查无法证明没有共同上游或模型训练接触。项目来源经过人工筛选，不能从通过率推断 GitHub 项目的整体质量。

[来源元数据](sources.json) · [获取前的承诺](source-plan.lock) · [287 份文件的锁定摘要](source-lock.json) · [工程筛查协议](protocol.json) · [运行一](measurements-1.json) · [运行二](measurements-2.json) · [两批来源声明核对](licensing.md)

上游工程不随仓库发布。保留项目的许可、来源和第三方素材说明。分组和上游提交对外可见，留出仅指开发过程中的隔离。本轮只自动检查留出候选，不向模型发题。下一步限开发组核实电路需求、可替代器件、可测行为、故障状态与无关部分的保留要求。开发题经过正反例和独立验收后，才有依据讨论等价的留出工单。

## 复验

从仓库根目录运行。第一条只复核记录、来源承诺和评分逻辑。第二条只核验本机已缓存的上游文件。缓存为空时会退出，无默认联网行为。

```sh
uv run --frozen copperloop pool check docs/evaluation/v39
uv run --frozen copperloop pool sources docs/evaluation/v39
```

如需从固定 GitHub 提交补齐公开资料并重跑，准备本地 Docker 镜像。Docker 不在以下步骤中拉取镜像。每个工程只向一个非特权、无网络、只读根文件系统的容器提供自己的已核验副本。每次执行使用新输出目录。比较命令验证两轮镜像一致性，并保留受阻和未决项。独立重建的镜像标识可能与历史记录不同。

```sh
uv run --frozen copperloop pool sources docs/evaluation/v39 --fetch
for pass in 1 2; do
  uv run --frozen copperloop pool screen docs/evaluation/v39 \
    --image copperloop-kicad --out "runs/screen-$pass"
done
uv run --frozen copperloop pool compare docs/evaluation/v39 runs/screen-1 runs/screen-2
```
