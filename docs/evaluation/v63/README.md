# PCBA-Bench 公开校准复核

十题中，**三题可用作历史成对对照**。这说明同一环境下，空提交得 0 且参考解得 1。没有执行新的官方任务。十题的合成文件交接均重复通过，只验证两个目录的使用方法。

| 题型 | 题数 | 空提交得 0 | 参考解满分 | 参考解部分分 | 未评分场次 | 成对通过 |
|---|---:|---:|---:|---:|---:|---:|
| 新建 | 4 | 4 | 2 | 0 | 2 | 2 |
| 升级 | 3 | 2 | 1 | 1 | 2 | 1 |
| 变更 | 3 | 2 | 0 | 1 | 3 | 0 |
| 合计 | 10 | 8 | 3 | 2 | 7 | 3 |

## 如何复查

在仓库根目录运行。首个命令检查[试验约定](PLAN.md)、读入程序、源记录、两轮演练摘要和汇总。第二个命令导出本地单文件页面，可筛选待查项并展开每题。末两条只读数据。

```sh
uv run --frozen copperloop portability check docs/evaluation/v63
uv run --frozen copperloop portability report docs/evaluation/v63 --out review.html
uv run --frozen copperloop portability inspect docs/evaluation/v63 ht-ktl-v2.0-upgrade
uv run --frozen copperloop portability diff docs/evaluation/v63 docs/evaluation/external/first-three.json
```

[历史记录](../external/README.md)的来源是[作者公开的固定版本](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)。以任务标识核对题包、环境、工具版本与正式结果。首三题和后七题构成二十场。四题八场诊断、两场调试和一个环境探针各自保留用途。参考解部分分来自 ht-fer 和 pf-desk。未评分继续使用空值。环境方面，六题声明 root，其中三题成对通过。只有 ht-ktl 有明确要求 UID 0 的诊断。九题曾观察到 Landlock 返回 errno 38，其中两题成对通过。两种线索均不足以解释全部失败。

导入接受以 [controls](../../../ci/pcba_public_controls.py) 格式保存的脱敏末阶段记录。上限 64 KiB，嵌套深度上限 8。每题都须有空提交和参考解。变更题包或构建上下文优先标记为不同任务，环境差异仍完整列出。缺少观测会标为 partial_environment。字段相同只能说明已记录部分一致。导入来源未经认证，即使两侧都符合预期也不会被采纳。保留结果缺失、差异侧别与未导入题号。

## 重做文件交接

使用已在本地通过校验的最小运行镜像摘要 GUEST。两批各十题，每次创建独立生产和消费容器。无网络、无宿主目录挂载，使用 UID 65532。只接受精确匹配题号、路径和镜像标记的单文件 tar。rf-dock 使用 /app/output，其他九题使用 /app/submission。测试还用原脚本的 submission 解析器逐题确认路径。跨题、跨路径、缺失和异常均不能通过。

```sh
for n in 1 2; do
  uv run --frozen copperloop portability exercise docs/evaluation/v63 --guest "$GUEST" --out "transport$n"
done
uv run --frozen copperloop portability compare docs/evaluation/v63 transport1 transport2
```

两批逐字节一致。[记录](summary.json)可以复算，不能单凭记录证明容器真实执行过。标记不涉及官方生产器、真实工程、编译或评分。后续可在支持相应内核能力的宿主上逐题复查，保留原始对照、隔离方式和每一侧的失败，不为追求复现率扩大权限或更换评分逻辑。
