# 一套八层板升级交付在公开题上得了多少分？

[约定](PLAN.md) · [协议](protocol.json) · [逐次结果](observed.json) · [本地验收](../v81/README.md) · [控制器](../v80/README.md)

| 执行顺序 | 空提交 | 自有工程 | 作者参考 |
|---|---:|---:|---:|
| 空 → 自有 → 参考 | 0.00 | 0.26 | 1.00 |
| 参考 → 自有 → 空 | 0.00 | 0.26 | 1.00 |

一次新产品开发题，两次交付的内容逐字节相同。六次都返回一致的双读值，固定异常词表无命中。自有工程两次执行用时分别约 114 s、152 s，不含此前生产和两版 KiCad 验收。计时受并发回归影响，不能作为性能对比。总分 0.26 不能解释为完成 26% 的要求，未获得分项归因。严禁用总分反推隐藏权重或针对总分循环试配。

## 能确认的差距

即使本地有图板一致、数字回放、制造文件和单独电阻模型，完整工程在公开环境里仍落后参考解 0.74 分。这个差距成立于一份固定交付和此快照。它不能区分硬件、控制策略与仿真假设的贡献。交付来自手工设计的专用程序，不支持模型排名或对新产品泛化的结论。

额外锁定了基线的 80 个网络编号项，只有声明的 4 个未用引脚允许改名。比对新增 19 个封装和 50 个焊盘，反向验证重复焊盘、修改孔径、移除锡膏层和互换网络编号均被拒绝。保留 8 条继承的孔距错误，不能放行制造。

## 使用

```sh
uv run --frozen copperloop hubtrial check docs/evaluation/v82
uv run --frozen copperloop hubtrial report docs/evaluation/v82 --out runs/new-review.html
uv run --frozen copperloop hubtrial report docs/evaluation/v82 --project runs/my-hub/project --out runs/project-review.html
```

默认离线复读两批归档。带工程时只接受 v81 同一摘要的文件集合，报告含公开基线修改后的铜层投影，请保留来源说明。原生重跑入口为 ci/pcba_hub_trial.py，需与事前策略一致的两套独立生产目录、本地缓存和固定镜像。交接层仅在专属容器搬运发行文件，独立设计程序接触不到答案、测试或分数，主机只取总分与事前定义的异常信号。

上游为 [hhhhhhejia/PCBA-Bench 的指定发行快照](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)，许可 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。更改内容见[工程记录](../v81/README.md)。
