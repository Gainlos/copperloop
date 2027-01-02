# v1.4.0 · 局部修订能保留什么？

**只看原工单通过率，整份替换更高。加上保留原稿偏好的要求，局部修订多交付 5 份。** 供电扩展 P01 和跨批次替代件 K01 各有 8 份草稿。12 份首稿有故障，另 4 份通过。局部策略修好其中 10 份，另外两份因缺少整个新增支路或多处断连转人工。操作者在报告中可以查看每份提案、修改字段、审批结果和终评失败项。

| 同一组首稿 | 原工单通过 | 通过且保留偏好 | 修复 | 由通过变为失败 | 校验回滚 |
|---|---:|---:|---:|---:|---:|
| 原样交付 | 4/16 | 4/16 | 0/12 | 0/4 | 无修改 |
| 整份替换 | 16/16 | 9/16 | 12/12 | 0/4 | 13/13 |
| 局部修订 | 14/16 | 14/16 | 10/12 | 0/4 | 10/10 |

| 工单 | 原样通过 | 整份替换通过 | 局部修订通过 | 整份替换通过且保留 | 局部修订通过且保留 |
|---|---:|---:|---:|---:|---:|
| P01 | 2/8 | 8/8 | 6/8 | 4/8 | 6/8 |
| K01 | 2/8 | 8/8 | 8/8 | 5/8 | 8/8 |

[预先登记的比较方案](PLAN.md) · [工单与首稿承诺](protocol.json) · [公开修改策略](APP.md) · [审批和首稿记录](closure.json) · [原生测量](measurements.json) · [逐稿结果](summary.json)

## 结果如何解读

新增 8 份首稿分别保留了一条与模板不同的输入走线，或采用倒序批次清单和 CRLF 换行。独立检查仍按原始工程标准判断通过。额外指标只考察原稿中的走线条目和顺序、清单行序与换行是否保留。P01 原有走线需按原顺序成为交付走线列表的前缀。它不能识别所有几何等价的重排。K01 按批次逐格比对，只有相应行序及格式改变时才扣保留指标。

整份替换在 7 份新增首稿中覆盖了原来的偏好。8 份中剩下的 1 份是完整 K01 倒序清单，审批时发现没有实质工程改动，保留原稿。局部修订在这些新增首稿上有 7 份同时达成两项目标，1 份转人工。此处用明确的偏好测试编辑范围，不能推断所有用户都希望保留上述格式。原始 8 份与 [v37](../v37/README.md) 的首稿逐字节匹配，历史得分不变。

局部策略花费约 82.85 秒诊断和提出修改，审批复核再用约 58.49 秒。整份替换只为每组工单生成一份完整候选，合计约 1.70 秒，审批复核约 94.39 秒。两种策略的搜索工作量不同，时间仅作这台机器的观察。审批由脚本执行。终评对不同文件指纹各跑一次 KiCad 10.0.8 和 ngspice 44.2。三组共有 16 份不同的提交，局部修复后的文件与某些完整首稿相同。K01 的联合分配在公开限制下只有一个可行组合。没有新模型请求，不能据此推断自主推理能力、泛化或用户实际节省的时间。

## 评分器中断和修订

K01 两批反接触发四条失败记录。首次原生终评与复核得到相同的四项，分别按批次 ID 和提交的 CSV 行序排列，导致第六份结果核对中断。[原始锁](lock.json)、[前五份](partial.json)、[触发样例](incident.json)和[比较规则修订](AMENDMENT.md)均已保留。复核从原始清单恢复行序，避免 JSON 的键排序掩盖问题。

[修订锁](lock-v2.json)只更换本次研究的比对适配器。完整核对两个失败列表，保留重复次数，其他字段仍逐项相等。对同一份封存输入重新执行全部 16 次，前五份测量负载逐项一致，第六份的测量也复现。结果表只使用重跑数据，未把中断计作用户设计失败。

## 离线复核

```sh
uv run --frozen copperloop repair check docs/evaluation/v40
uv run --frozen copperloop repair report docs/evaluation/v40 --out runs/repair.html
```

## 本地工程操作

先按 [v37 的方法](../v37/README.md#从工单到审批的本地演示)导出两个公开套件。下面的第一条命令会重新构造 16 份开发草稿并核对摘要。第二条只生成一份供人审查的提案。使用全新输出目录。

```sh
uv run --frozen copperloop repair prepare docs/evaluation/v40 runs/kits --out runs/starts
uv run --frozen copperloop repair propose runs/kits/P01 runs/starts/P01/missing --out runs/review-one
uv run --frozen copperloop change stage runs/kits/P01 runs/starts/P01/missing runs/review-one/candidate --out runs/approval
```

只有状态为 `proposed` 才有候选目录。先查看 `report.json` 与阶段性记录，再按 v37 的指纹确认、拒绝或回滚步骤操作。下列实验命令仅供开发回归，按协议模拟审批。原生终评还需要固定版 ngspice、KiCad 和匹配版本的官方演示工程。

```sh
uv run --frozen copperloop repair exercise docs/evaluation/v40 runs/kits runs/starts --out runs/paired
uv run --frozen copperloop repair score docs/evaluation/v40 runs/paired --out runs/replayed
```

安装包在 macOS 临时目录下还暴露了路径别名问题。仅把文件和来源根目录统一解析为真实路径。参见[复验说明](portable/README.md)，原测量与[新适配器测量](portable/measurements.json)逐项比较，除耗时和程序承诺外须完全一致。
