# v1.2.0 · 同一首稿的修订与回滚

在两项公开工程变更上，脚本分别提出一份完整候选。每项工单有四份首稿，原样交付通过 1 份，允许以合格候选替换后通过 4 份。六次采纳都能逐文件恢复首稿。另外两次安全对照向合格首稿提供错误候选，审批流程两次均拦下，独立评分器也证实它们会导致回归。

**这组结果衡量固定脚本替换、审批与终评的配合。** 每题只生成一个完整候选，部分首稿由该候选注入故障得到。同一候选被重复使用，三次修复不能当作三种独立解法。没有新模型请求、用户审批记录或未见产品。没有测量模型阅读诊断后自主改稿的能力。

[预先声明的方案](PLAN.md) · [封存输入](closure.json) · [原生测量](measurements.json) · [配对结果](summary.json) · [T00 布线审查](APP.md) · [PCBA-Bench 外部兼容性](../external/README.md)

| 开发工单 | 首稿失效原因 | 首稿通过 | 最终通过 | 新增回归 | 额外错误候选 |
|---|---|---:|---:|---:|---|
| P01 供电扩展 | 缺少新输出、供电支路超限、回地线断开 | 1/4 | 4/4 | 0 | 低容量支路被拦截 |
| K01 三批器件替换 | 原件无库存、L02 反接、L01 替代件数量不足 | 1/4 | 4/4 | 0 | L02 反接被拦截 |

## 本地核对和交互查看

```sh
uv run --frozen copperloop change check docs/evaluation/v37
uv run --frozen copperloop change report docs/evaluation/v37 --out runs/change.html
```

打开 HTML，切换产品、首稿、候选与最终交付。点击额外安全测试可以查看被拦截候选的实际终评。离线命令复算归档测量与决策，不重新执行 KiCad。每一项都关联输入文件和完整工程的指纹。每题的一次搜索、每次审查、恢复与每份不同提交的原生验收耗时分开记录。计时受宿主机负载影响，不宜用作性能排名。

### P01 · 在原有传感器上增加输出

[公开自测](../../../src/copperloop/engineering/rail.py)按四节点网络做梯形积分。先筛标称，再检查所有容差角点，按最差归一化余量选择元件。采用下排布局模板。重新导出后，在副本上执行 ERC、DRC、原理图与 PCB 逐引脚核对、原有设计对象和规则保留检查、BOM 比对、机械与铜长限制。物理检查失败时禁止把理想网表的预估当作实物结果。

完整候选由 VIN 取电，使用 1.1 kΩ 和 1.5 μF，新增走线 76.2 mm，限额 80 mm，单板采购 24 美分。终评从保存板重新取值，按 [P01 复评协议](../v29/README.md)调用 ngspice，复核临界值。共有 61 条时点要求，每条覆盖标称值和 64 个容差角点，合计 3,965 个仿真测点。原传感器最差的归一化余量出现在供电跌落后 20 μs，4.975576 V，要求 4.975 至 5 V。理想模型不涵盖寄生参数、热行为或实际量产。

### K01 · 原件停产后的跨批次替代

[公开自测](../../../src/copperloop/engineering/led.py)从三个导出工程的实际焊盘和 R910 读取约束，用二极管方程、偏移下的最小焊接覆盖、极性、高度与合并库存选择订单。只更改 BOM 与贴装表。L01 采用 BX3 90°，L02 采用 BX1 180°，L03 采用 BX2 270°，三个批次各 200 件，合计 3,000 美分，恰好达到上限。独立终评从原始工程重建三块板，检查 57 个电流测点、焊盘和总采购。型号与库存来自合成目录，不构成选型推荐。

## 从工单到审批的本地演示

P01 需要 KiCad 10。K01 的原始项目由固定的 KiCad 10.0.8 官方示例生成。可在带示例的离线镜像中执行下列命令。所有输出目录必须是新的。示例中的审批由操作者决定。

```sh
uv run --frozen copperloop expansion export P01 --out runs/kits/P01
uv run --frozen copperloop replacement export K01 --out runs/kits/K01
kit=runs/kits/P01
uv run --frozen copperloop change propose "$kit" --out runs/proposal
uv run --frozen copperloop change stage "$kit" "$kit" runs/proposal --out runs/review
cat runs/review/proposal.json
```

第二个工单路径表示直接用未修改的起始提交。也可另传仅含 patch.json 或两张 CSV 的首稿目录。确认 `original/` 和 `candidate/` 的差异，以及各自检查项后，将 stage 输出的 approval_sha256 留在审核目录之外。若不采纳，在 decide 中用 `--reject` 代替 `--approve` 及其参数。已采纳的变更可按同一批准指纹恢复。

```sh
read -r approval
uv run --frozen copperloop change decide "$kit" "$kit" runs/proposal runs/review \
  --approve "$approval" --out runs/export
uv run --frozen copperloop change revert runs/review --approve "$approval" --out runs/restored
```

每个目录只能作一次决策。过期、拒绝或候选检查失败时导出首稿。文件变化或证据不符时中止。默认 900 秒的有效期只绑定本次审查。指纹不认证人员身份，目录锁无法阻止另开会话，原始工程始终只读。技术范围限定为两个预先固定的工程包。

## 重新执行实验

```sh
uv run --frozen copperloop change exercise runs/kits --out runs/pairs
uv run --frozen copperloop change score runs/pairs --out runs/physical-evidence
```

第一步按预先声明的脚本模拟批准并核对回滚。第二步需要 KiCad 10.0.8、ngspice 44.2 和同版本示例。对八份不同提交逐一评分，先完成所有自检与封存，再启动终评。两次安全测试复用同一批文件的已核验结果。新执行的耗时会改变本地封存指纹，勿用新记录覆盖本档案。
