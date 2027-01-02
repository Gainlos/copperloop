# 总分以外，可以确认哪些验收状态？

[计划](PLAN.md) · [测前锁定](protocol.json) · [回执](result.json) · [取值代码](../../../src/copperloop/disclosure/reduce.py) · [原题、许可与操作边界](../v72/README.md)

**可比类别为 0。** 本次空提交 0、参考解 1，原版和改版各 0.29。两版均未读到十种预设类别中可确认的状态，20 个未知。四次均有有效成绩，无超时、无未评分。不能判断上游是否存在更细的反馈，也不能断言两稿分项相同。停止探测，保留无法定位的结论。后续[电路量具](../INSTRUMENTS.md)按独立工程假设验证。

## 回执范围

来自[公开发行](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)的同一开发产品。只在两份自制稿评分结束后，在验收容器里检查十种预定名称及同义词。范围为交付、装配、机械、制造、图板、接口、电压、电流、时序和热。只有直接布尔或通过、未通过枚举才构成观测，缺失、冲突和不能解释的值都输出未知。原始对象不出容器。对照沿用原命令。历史总分与开发者对题目的已有了解都无法消除，禁止称为盲测。

## 复查

前一条校验静态档案。物理重跑需先按[上一轮](../v74/README.md)准备环境和两个工程，在新目录执行。只比较摘要，不覆盖本次记录，也不从分数寻找其他词。

```sh
uv run --frozen copperloop disclosure check docs/evaluation/v75
uv run --frozen python -m ci.pcba_disclosure runs/dock-self runs/component/dock --out runs/public-review
uv run --frozen copperloop disclosure compare docs/evaluation/v75 runs/public-review
```
