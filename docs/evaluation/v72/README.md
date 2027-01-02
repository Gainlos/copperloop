# 四层笔座的首次外部评分

[试验约定](PLAN.md) · [锁定设计](protocol.json) · [双批回执](batches.json) · [程序](../../../src/copperloop/docking) · [上游发布](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)

**自制设计两次均得 0.29，未满分。** 两批均重新生成全部七件，按字节核对，独立检查得分文件与结果 JSON。新工作是将独立设计交给上游公开题终评，覆盖题数增加一项独立提交。该题早已在历史[三项对照](../external/README.md)之内，成对校准总数仍为 3/10。

| 批次 | 空提交 | 参考解 | 独立方案 | 独立方案耗时 |
|---|---:|---:|---:|---:|
| 1 | 0 | 1 | 0.29 | 102.575 s |
| 2 | 0 | 1 | 0.29 | 108.293 s |

完整耗时含每次角色容器的启动与文件交接，独立方案还含两版原生复查，不含环境构建与探针。不能横向当作解题速度。两批独立结果均观察到只读文件系统、缺文件相关诊断。这是固定词表的命中情况，既不知道影响了哪一步，也不能据此推断失分来自环境。保留 0.29 原分，后续实验单列。

## 自制电路与交付

对照公开题 rf-dock-v0.1-design，手写一个确定性生成器。TLV75533PDBVR 提供标称 3.3 V，在笔座回路低侧用 200 mΩ 分流，ADS1015IDGSR 在分流两端引出差分读数。转换器和总线上拉从分流前取电。接点间距和翻转在器件面检查。转换器地址 0x48，配置 0x0AC3，正差分连续采样，满量程 ±256 mV，12 位，标称 3300 次/秒。按理论值换算，一码为 125 µV 或 625 µA。25 mA 和 250 mA 分别对应 0x0280 与 0x1900。理论比例并不保证温度、稳压瞬态或不同采样相位下的准确度。参考 [TI 稳压器资料](https://www.ti.com/lit/ds/symlink/tlv755p.pdf)和 [TI 转换器资料](https://www.ti.com/lit/ds/symlink/ads1015.pdf)。

板框 50 × 24 mm，四层，厚 1.6 mm。13 件、38 个引脚、44 段线和 18 个过孔。交付物为 PCB、原理图、工程规则、符号库及表、BOM 和主机配置。使用题内 KiCad 9 库的原始封装。外层电源线和独立取样线、内层地和电源面、底层地。供电与笔端的正负方向及主机针脚印在顶层丝印。没有实际装配或硬件测量。

- KiCad 9.0.8 的原生 Python 接口读回、清除铺铜、重铺保存，再运行 CLI，DRC、ERC、未接和一致性均通过。
- KiCad 10.0.8 在另一副本执行重铺保存、DRC、ERC 和一致性检查。零错误、零未接、零图板差异。13 个 KiCad 9 封装与该版库存在差异，全部保留告警。
- 静态检查另行核对交付指纹、引脚、层叠、触点、BOM、主机参数和固定铜形。仅用于这一稿的防漂移，不支持任意改线。38 项读回测试覆盖层叠调换、取样反接、额外铜桥和量程篡改等情况。开发时发现并修复了 VIN 过宽与地过孔短接、未接脚网名、独立库版本、料号字段和接收器空白格式问题，全部早于首次打分。

## 角色隔离与可复验范围

仅部署 [hhhhhhejia 发布的版本](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/blob/fbccbf2c5963aa622b4497722a574a8c49b25cec/README.md)，元数据声明 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。导入前验证清单、LFS、题包、成员路径、基础镜像和构建上下文。生产进程只有说明、14 项公开标准与器件表、四个本地程序文件、工具环境。读取目录及文件摘要不符即停。没有注入题库、答案、评分脚本、历史日志或开发仓库。交接限定为七个标准 USTAR 普通数据文件。拒绝链接、路径冲突、超限、脚本名和不完整的交付。宿主重包并用事前锁定的指纹逐字节核对，之后才在独立评分容器内放入上游测试。只对已知、冻结的提案开放外部评分。不能单凭文件名、摘要或本地回执保证执行任意输入安全。

运行中禁用网络、宿主目录挂载、额外能力和新权限。沿用历史本机运行配置，所有角色为 65532，区别于发布包要求的 root 评分身份。其他宿主的镜像 ID、ABI 和工具版本可能无法通过本机锁定检查。只比较最终验收，未执行完整 Harbor 作业。单一开发产品，重复只验证可复现性。设计由开发者与助手编写，独立进程无在线模型决策，不能计入 Agent 盲测或模型排行。

## 复核

前三条只读已脱敏记录。其余命令在 checkout 根目录运行，需要预先校验的本地题包缓存、两版镜像和本机相同工具条件。trial 会重跑三侧，要求使用全新输出路径。compare 不采纳外来成绩。verify 校验已有工程指纹和静态语义，不触发原生重测。

```sh
uv run --frozen copperloop dock check docs/evaluation/v72
uv run --frozen copperloop dock inspect docs/evaluation/v72 --batch 1
uv run --frozen copperloop dock report docs/evaluation/v72 --out dock.html
uv run --frozen python -m ci.pcba_dock export --out runs/dock-self
uv run --frozen copperloop dock verify docs/evaluation/v72 runs/dock-self
DOCK_PROJECT=runs/dock-self uv run --frozen pytest -q ci/check_dock_readback.py
uv run --frozen python -m ci.pcba_dock trial --out runs/dock-triplet
uv run --frozen copperloop dock compare docs/evaluation/v72 runs/dock-triplet
```
