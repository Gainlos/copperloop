# 同样通过图板检查，为什么三套选型仍被拒绝？

[准入与计划](PLAN.md) · [文件摘要、控制反例和原生记录](study.json) · [电路条件](../v88/README.md) · [迁移目标](../TRANSFER.md)

**两轮均生成五套能打开的原生子工程，两套满足限定的稳态模型。** 从磁盘重读后，第二套能正确识别全部杆位，触点电流仍超限。仅凭图板检查就会误收这三套不合格设计。

| 工程 | R1、R4、R6 阻值，Ω | 两版 DRC 和 ERC 错误 | 静态结果 |
|---|---|---:|---|
| 1 | 1600 / 51000 / 10700 | 0 | 按下超上限，故障电流与本地功耗越界 |
| 2 | 2230 / 22000 / 6040 | 0 | 故障接点电流越界 |
| 3 | 4930 / 51000 / 10700 | 0 | 通过 |
| 4 | 6040 / 51000 / 11500 | 0 | 通过 |
| 5 | 22000 / 6040 / 82000 | 0 | 按下低于下限 |

## 交付和独立复核

从[公开目录](../v88/README.md)确定 13 个采购条目。KiCad 9 载入标准封装，生成 45 × 34 mm、1.6 mm 双层板。J3 为手柄信号和回路地，J5 为理想 12 V、5 V、窗口输出和回路地。双比较器开集电极输出共用上拉，按下时要求信号高于下限且低于上限。U1 的 2、3、5、6 脚依次读入下限、信号、上限、信号。原理图中分区表示连接器、取样、参考、比较器、上拉和旁路。

- 根据焊盘距离逐网构建生成树。借用[已有迷宫布线器](../../../src/copperloop/hubeco/traces.py)，封闭中间层，只走正反两面。共 26 条连接、79 段走线、11 个过孔，总长 236.822 mm。板上没有铺铜，重新填充命令照常执行。
- 正式两批重新生成原理图和局部库，写出、读回后分别运行 KiCad 9.0.8 与 10.0.8。13 件、34 个引脚、8 网，XML 与按功能单独定义的引脚表一致。无开路、图板差异、ERC 或 DRC 错误。两版分别导出九层 Gerber 和一份 Excellon。9 版无警告，10 版仍有 13 个封装库差异警告。首个开发版只有原理图包含厂商字段，在 10 版产生 13 项图板差异。补齐 PCB 厂商字段后才进入正式检查。
- 对每个版本读取 BOM、原理图实例、PCB 封装、焊盘与接线。根据实际料号重算十项余量，对照来自[手柄工况](../v88/README.md)的两个合格和三个故障见证。仿真数据沿用上一步。10 个独立破坏性样例均在离线审核时被拒，包括反接比较器、删线、改规则和料号冲突。控制样例不属于正式交付，没有为负控逐个重新运行 KiCad。
- 本地派生工程和 PDF 不随源代码分发。上游数据来自 [PCBA-Bench 公开数据集](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)，按[署名 4.0](https://creativecommons.org/licenses/by/4.0/)改编。测试接口和子板均是自行设计，标准封装保留原库条款。无作者背书、官方分数或模型调用。

这是评测夹具。没有验证输入电源保护、灯具、电源时序、真实比较器延迟和安全功能。禁止生产、接电或装车。

## 复核入口

```sh
uv run --frozen copperloop leverboard check docs/evaluation/v89
uv run --frozen copperloop leverboard inspect docs/evaluation/v89 2
uv run --frozen copperloop leverboard verify docs/evaluation/v89 3 "$PROJECT"
```

check、inspect 核对锁定的原生记录与静态判据。verify 再读取指定工程，文件须保持导出原样。新做原生验收需本地[公开包、标准库和镜像](../v88/README.md)。目录必须尚不存在。compare 重读每份文件以及新生成的两版检查回执。

```sh
uv run --frozen python -m ci.leverboard rerun
uv run --frozen copperloop leverboard compare docs/evaluation/v89 rerun
```
