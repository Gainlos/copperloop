# v1.1.3 · 七次仿真异常能否判定

**七份原始电路都满足本次审计的交流幅值要求。** 这七场均属于 H02，旧评分器因为 ngspice 的直流工作点警告而提前终止。两遍独立执行逐字节复现同一份[配对结果](summary.json)。保留 [v34](../v34/README.md) 和 [v35](../v35/README.md) 的正式成绩。本轮未重新调用模型。

| 队列 | 交付数 | 原通过仍通过 | 原物理失败仍失败 | 原电气失败仍失败 | 原运行异常在影子评测通过 |
|---|---:|---:|---:|---:|---:|
| v34 模型 | 10 | 8 | 0 | 0 | 2 |
| v35 模型 | 49 | 41 | 3 | 0 | 5 |
| v34 确定性对照 | 12 | 0 | 0 | 12 | 0 |

在 96 场模型会话中，只有 59 场交付了可复核的文件。未交付的 37 场仍留在各自的正式分母里。两批模型运行时限不同。交付数、测点数和产品数分别报告。两题共用一个载板，无法据此推断其他工程的误判概率或模型排名。

## 为什么可以给出影子判断

按[事先记录的规则](PLAN.md)和[源码指纹](lock.json)，先验证全部会话与预览记录，再用未修改的原评分器从四份交付文件重建证据。要求原生判定、保存板、采购与物理检查保持一致。从保存板和网表提取连接，使用独立的 48 位十进制星网消元计算每个激励、元件容差组合与测量信号的幅值，按名称和边界逐项核对原电路的 ngspice 输出。

七次异常都能在同一份未经修改的电路上复现。仅当确认直流悬空节点、诊断内容完全符合限定形式、正频交流测量全部保留、两次原电路结果均与独立计算一致时，才进入额外的稳定性检查。1 TΩ 和 10 TΩ 两个泄放电阻仅存在于额外副本中，任一副本跨越限值都会否决本次判断。

| 会话 | 原始交流测点 | 超限 | 原记录 | 影子判定 |
|---|---:|---:|---|---|
| s02 | 204 | 0 | 运行异常 | 通过 |
| s24 | 204 | 0 | 运行异常 | 通过 |
| b02 | 396 | 0 | 运行异常 | 通过 |
| b05 | 204 | 0 | 运行异常 | 通过 |
| b14 | 204 | 0 | 运行异常 | 通过 |
| b57 | 204 | 0 | 运行异常 | 通过 |
| b62 | 204 | 0 | 运行异常 | 通过 |

有测量结果的模型设计共 56 份，合计 8,508 个测点。其中七场原未决设计有 1,620 个测点。没有证据说明这些设计在直流偏置、启动瞬态、器件非理想特性或实物上同样有效。已知结果后的追溯审计不能充当首次盲测。

## 独立标签与拒判

两种解析电路得到 3 个明确合格和 3 个明确不合格对照。误放 0/3、误拒 0/3，明确标签中未决 0/6。其余 9 项要求保留未决，实际 9/9。包括压线、断开、仿真中断、遗漏和重复测点、未知警告、错误节点、修改输入和篡改幅值。压线策略比工单的闭区间判定更保守。断开的电气对照只测拒判，完整 PCB 未连线则必须触发物理失败。标签只覆盖列出的人工控制，历史交付没有独立人工真值。

## 离线核验与原生复验

在仓库根目录运行。第一条命令验证旧研究、策略、配对身份、状态转换、对照计数和两遍摘要的指纹。它信任已归档记录，不会运行 KiCad。第二条命令要求 ngspice 44.2，重新执行公开电气对照。第三条要求 KiCad 10，独立执行公开板的物理预检。

```sh
uv run --frozen copperloop adjudicate check docs/evaluation/v36
uv run --frozen pytest -q tests/test_adjudication_native.py
uv run --frozen pytest -q tests/test_workbench.py
```

原始工单、提交和原生测量留在保管端。以下流程需在封存预览所用的数值环境中运行。FIRST、SECOND 指向两批已关闭的会话，IMAGE 是本地 Dockerfile.kicad 镜像。只向断网容器挂载临时工作目录。重新运行时选用新输出目录，勿覆盖原档案。

```sh
A=docs/evaluation/v36
uv run --frozen copperloop adjudicate verify "$A" --first "$FIRST" --second "$SECOND"
for n in 1 2; do
  uv run --frozen python ci/cohort_native.py --image "$IMAGE" --out "$PRIVATE/replay$n" \
    adjudicate run "$A" --first "$FIRST" --second "$SECOND"
  cmp "$A/summary.json" "$PRIVATE/replay$n/summary.json"
done
```

## App 的提交前物理自检

```sh
uv run --frozen copperloop workbench fixtures --out runs/dev-boards
uv run --frozen copperloop workbench preflight runs/dev-boards/clean --out runs/check-clean
uv run --frozen copperloop workbench verify runs/dev-boards/clean runs/check-clean
uv run --frozen copperloop workbench preflight runs/dev-boards/short --out runs/check-short
```

最后一条预期返回 1 并指出短路涉及的焊盘和线段。另有 clearance 和 open 两个负例。预检凭证绑定 T00 工单、四份输入文件和 KiCad 版本。复验重新执行 ERC、DRC 和一致性检查，并重建证据比对。结果 0 表示通过本项公开检查，1 表示发现问题，2 表示输入或证据异常。T00 的物理预检没有电气验收权限。
