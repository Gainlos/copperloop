# VP-AUX 第三款整板的公开校准

[预注册](PLAN.md) · [输入与程序摘要](protocol.json) · [六份有限回执](observed.json) · [工程与独立双版本复核](../v97/README.md) · [下一轮](../SELFTEST.md)

**两批空提交与参考都有效。两次自有工程均未取得分数。** 经授权的 [PCBA-Bench 公开任务](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench) vp-aux-v0.1-design 已经用于开发，同一份工程来自两次独立生成。先后更换运行次序，使用同一输入、同一离线镜像与受限交接方式。

| 批次 | 第一次 | 第二次 | 第三次 |
|---|---|---|---|
| 正序 | 空提交 0，4.001 秒 | 自有验证阶段无分，45.358 秒 | 作者参考 1，682.777 秒 |
| 反序 | 作者参考 1，591.008 秒 | 自有验证阶段无分，36.114 秒 | 空提交 0，1.351 秒 |

两次均在验证阶段退出，外层超时数 0。受限记录不足以在环境问题、工程不兼容和验证器内部异常之间作出判断。缺失不能当作 0 或部分通过，不从耗时反推根因。按事前规则不补跑、不调参、不读取评分实现或未过滤的日志。对照结果能排除整条链路在全部输入上失效，不能证明能评价任意自有工程。

三款已见开发产品中，[笔座](../v75/README.md)与[扩展坞](../v82/README.md)有可用的自有分数。这次有第三款完整自有交付，能解释的自有分数仍为两款。没有新模型尝试。样板由工程人员选择电路结构和位置，算法负责部分参数与寻路。没有整机有效性、合规或生产结论。

## 本地复查

```sh
uv run --frozen copperloop velotrial check docs/evaluation/v98
uv run --frozen copperloop velotrial compare docs/evaluation/v98 BATCH_ROOT
uv run --frozen copperloop velotrial board docs/evaluation/v98 ORIGINAL_PROJECT GUARDED_PROJECT --out NEW.html
uv run --frozen pytest -q tests/test_velotrial*.py
```

check 核对已冻结的输入、两批状态、得分双读和交付绑定。compare 需要本轮隔离执行目录中的 started 和 trials。board 从 [v97](../v97/README.md) 的两份工程生成离线交互页，支持网络、器件、探针、顶层和底层比较。以上都不重新调用上游验证器。三条线的投影是几何诊断，不能证明电气性能。
