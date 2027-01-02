# 工程与仪器配置一起审批

[场景约定](PLAN.md) · [复核回执](summary.json) · [采样误差与最少换件依据](../v64/README.md)

PWR10-cc-3 的两路监测器只调整第二路。受测通道的 R703 从 220 换为 180 kΩ，R704 从 1,200 换为 820 kΩ。仪器由等待 8 µs、每窗 24 µs、两读改为等待 2 µs、每窗 56 µs、一次读取。最终读取时刻仍为 58 µs。读数误差由 14.4027% 降为 3.6402%，原线在读窗末的偏差由 1.7016% 降为 0.0801%。这是开发模型最差离散端点的模拟结果。

## 先复核再做决定

以下命令只面向[三块已准入的开发板](../v47/README.md)。check 和 inspect 离线复算演练记录。准备真实副本还需要本机既有缓存。stage 和 decide 需要与 v64 一致的本机原生镜像 IMAGE。各命令从仓库根目录执行，输出目标必须是新目录。

```sh
A=docs/evaluation/v65
uv run --frozen copperloop adoption check "$A"
uv run --frozen copperloop adoption inspect "$A" combined
T=PWR10-cc-3
uv run --frozen copperloop adoption prepare "$A" "$T" --out runs/probe-pair
uv run --frozen copperloop adoption stage "$A" "$T" --image "$IMAGE" \
    --pair runs/probe-pair --session runs/probe-review --ttl 900
```

prepare 按带检查的固定方案准备 before 和 after 两个完整副本。每个副本内含 project 目录和单独的 fixture.json。若策略要求转人工，只生成 before 和提议记录。若原稿可用，复核仅生成沿用单据。也可用相同格式提供自行调整的候选。每次都从准入源文件和 v47 声明分别重建并核对输入。仅改时序时，两个完整工程字节必须相同。仅改电阻时，fixture.json 的工程摘要必须跟着改变，时间参数保持原值。

复核人查看 runs/probe-review/review.html，确认工单、位号、时序、模拟结果、最小改动和有效期。在会话目录外保存 stage 返回的 approval_sha256。HTML 只供查看，不能充当审批凭证。选择通过或拒绝时，将独立保存的值传给 APPROVAL，把 CHOICE 显式设为 approve 或 reject。下面的命令重新检查两份实时输入和证据。只有 adopted 状态可以使用候选副本。

```sh
uv run --frozen copperloop adoption decide "$A" "$T" --image "$IMAGE" \
    --pair runs/probe-pair --session runs/probe-review \
    --choice "$CHOICE" --approval "$APPROVAL" --out runs/probe-copy
```

如果需要撤回已采纳方案，以下命令只将核实过的冻结原件和对应程序恢复到新的位置。旧稿有可能无法满足新设备要求。已有目录均不覆盖。

```sh
uv run --frozen copperloop adoption restore "$A" --session runs/probe-review \
    --approval "$APPROVAL" --out runs/restored-probe
```

## 受控演练

| 情形 | 每批 | 结果 |
|---|---:|---|
| 原稿合格 | 1 | 沿用，无可执行批件 |
| 只改时序、只换件、两者联动 | 3 | 均按测试决定导出，每次还原逐字节相同 |
| 显式拒绝、已过期 | 2 | 只导出原件 |
| 负载无解、功能合格但多改件 | 2 | 阻断候选，只导出原件 |
| 其他工单的程序、改错通道 | 2 | 在原生复核前拦截 |
| 决定前换回原时钟、错误外部指纹 | 2 | 拒绝过时审批，无导出 |

每批 12 个场景、18 次业务复核、26 次原生工程检查和 34 次仪器检查。两批分别执行，剔除时间和随机数的回执相同。按 v64 已封存的工程与负载子集重建原生记录摘要。实测还逐字节确认导出和还原。公开回执不包含工程原文、实时凭证或运行目录，无法脱离原件独立认证文件来源。两次复跑不会增加样本数。

```sh
for pass in left right; do
  uv run --frozen copperloop adoption exercise "$A" --image "$IMAGE" --out "runs/adoption-$pass"
done
uv run --frozen copperloop adoption compare "$A" runs/adoption-left runs/adoption-right
```

本地单写宿主、代码、存储和时钟均受信任。内容指纹不能证明用户身份。中断时可能留下不完整目录，只有完成回执可用。领取操作后不自动重试。需要重新提交新会话。以上测试使用程序控制的本地副本，没有更新在线工程、驱动实物仪器或代表用户批准生产。
