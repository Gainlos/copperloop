# v1.3.0 · 原生 KiCad 产品工程筛查

**九个来源中有两个工程达到结构条件，尚无通过全部验收的产品题。** 开发组没有通过项，留出候选 PWR02 和候补 LED03 达到结构条件。两者属于不同家族。保留原划分，不用候补替换未通过的开发题。下一批需要新增独立开发来源，暂不开展正式模型试验。

[筛查前的条件](PLAN.md) · [上游来源、版本与许可链接](SOURCES.md) · [79 个文件的指纹](source-lock.json) · [原生执行一](measurements-1.json) · [原生执行二](measurements-2.json) · [逐项结果](summary.json) · [保存差异诊断](variation.json)

| 工程 | 预分组 | 结论 | 发现 |
|---|---|---|---|
| LED01 | 开发 | 受阻 | DRC、原理图与板图一致性 |
| LED02 | 留出候选 | 受阻 | ERC、DRC、断连、一致性、引脚连接组差异 |
| PWR01 | 开发 | 未决 | 保存字节不稳定。另有 DRC、断连及一致性问题 |
| PWR02 | 留出候选 | 结构通过 | ERC 与 DRC 仍有警告 |
| SNS01 | 开发 | 受阻 | ERC、一致性 |
| SNS02 | 留出候选 | 受阻 | ERC、DRC、一致性、引脚连接组差异 |
| LED03 | 候补 | 结构通过 | ERC 与 DRC 仍有警告 |
| PWR03 | 候补 | 未决 | 保存字节不稳定。另有 ERC 与一致性问题 |
| SNS03 | 候补 | 未决 | 保存字节不稳定。另有 ERC、DRC、一致性、器件差异 |

每个固定提交都在两个独立、断网、只读根文件系统的非特权容器中执行 KiCad 10.0.8。项目文件来自经过完整性核验的临时只读副本，实际检查在容器内可写副本上运行。比较 ERC、补铜并保存后的 DRC、未连接项、原理图一致性、器件值与封装，以及多引脚网络对应的引脚集合。普通 ERC 与 DRC 警告单列。被排除的错误仍阻止准入。

**三项未决的原因。** 两次执行的连接和器件指纹以及报告计数一致，保存板的字节指纹不同。在两次额外导出中，PWR01、PWR03、SNS03 分别有 44、37、20 个封装对象不同。仅在附加诊断中将 UUID 字段替换为占位值后，解析树逐项相等。这个实验只能定位变化字段，无法证明引用关系一定安全。原始检查仍逐字节比较。三项即使排除保存差异，也都有独立的阻断条件。

这些结果取决于锁定版本、所带外部库和本次严格筛选标准。项目可能在上游环境正常工作。通过结构筛查不代表器件选型安全、行为验收通过或完成了实物验证。来源按仓库、提交和电路指纹初筛，无法排除跨项目派生关系或模型预训练接触。未向参与者发题，也未公开第三方源工程或详细保留题日志。

## 复验

只验已登记的两次原生记录，无需联网或安装 KiCad。

```sh
A=docs/evaluation/v38
uv run --frozen copperloop intake check "$A"
```

重新获取锁定的公开文件需要显式使用 `--fetch`。默认缓存为用户目录下的 `.local/share/copperloop/v1.3.0/sources`，不进入 Git。下载拒绝重定向与不符合指纹的旧文件。复验阶段需要本地 Docker 引擎和用 Dockerfile.kicad 构建的镜像。只将每个项目的只读数据副本和本地包代码置于独立容器。每次执行写入新的输出目录。

```sh
uv run --frozen copperloop intake sources "$A" --fetch
uv run --frozen copperloop intake sources "$A"
for n in 1 2; do
  uv run --frozen copperloop intake screen "$A" --image "$IMAGE" --out "runs/intake-$n"
done
uv run --frozen copperloop intake compare "$A" runs/intake-1 runs/intake-2
uv run --frozen python ci/intake_variation.py "$A" --image "$IMAGE" --out runs/variation.json
```

最后一条只在原有非留出项目上定位复验不稳定的原因。重新保存后的 UUID 可能再次变化。离线复核信任已归档的检查计数，原生重复执行才会重新解析工程。
