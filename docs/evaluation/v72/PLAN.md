# 笔座公开开发试验

采用 [PCBA-Bench 的十题快照](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)，作者 hhhhhhejia，元数据标注 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。本地读取 rf-dock-v0.1-design 的 instruction.md 和 environment/given 下标准与器件文件。工程设计、工具和统计代码为新写，数据包、测试、参考与未加工日志不随结果分发。

1. 一份开发题，历史空提交 0、参考解 1，已有环境可用。先开发、检查并冻结一套独立的程序设计，正式运行时不允许根据评分改稿。只允许工程和数据。候选提交目标 /app/output/dock。不给生产进程仓库、其他题目或历史文件。程序不访问 tests、solution 或评分日志。例行检查仅用公开需求与自身设计，外部评测器只读已经封存的提交。
2. 对同一工具链使用无网络、只读根、无 capabilities、非 root 的独立容器。不同于原始 verifier 身份。运行两批，空提交与参考解两侧优先。两侧不符仍保留独立结果并标注该批不可用作校准。对本地设计记录文件绑定、原生自查、外部两份 reward 相符情况、耗时与状态。生成失败、交接失败、超时、评分器无结果和有效零分分别记录。每次正式试验都保留，不用后续批次替换。
3. 只有一款已知开发产品、一个手写方案，无收费推理、独立能力盲测或实物。不能据此推出大模型能力、全库得分、硬件安全性或制造可靠性。不以任何外部分数替代本地 KiCad 10 回归。
