# v1.7.3 · 哪些问题能只改固件解决

[工单与接口](BRIEF.md) · [先导后冻结的协议](PLAN.md) · [判别范围](feasibility.json) · [两批汇总](summary.json) · [仿真收敛记录](CONVERGENCE.md)

S2 与 S3 的硬件和负载相同，初稿程序不同。S2 的等待 24 µs、接通 40 µs、连续读两次已经合适。S3 虽然同样花费 112 µs，却多等待了 16 µs，两个读窗分别少了 8 µs。原样 S3 在 B 版的最大误差为供电的 0.33757%。改成 S2 时序后仍有 0.21527%，超过 0.2% 上限。联合修改后为 0.19120%。这条反例说明，即使不再增加总时长，重新分配采集时间也会改变能否交付。

| 起点 | 原样最大偏差，单位为 VDD 的百分比 | 只调时序 | 只改硬件 | 联合搜索实际改动 | 联合结果最大偏差 |
|---|---:|---|---|---|---:|
| S1 | 0.25264% | 通过 | 转人工 | 只改程序 | 0.16768% |
| S2 | 0.21527% | 转人工 | 通过 | 只改硬件 | 0.19120% |
| S3 | 0.33757% | 转人工 | 转人工 | 两者都改 | 0.19120% |
| X | 1.16199% | 转人工 | 转人工 | 两者都改，96 µs | 0.19177% |

在四个需修订的起点上，原样 0/4，只调时序 1/4，只改硬件 1/4，联合 4/4。搜索量依次为 16,384、106,496、1,454,216、2,490,504 个计数单位。各方法均保留已合格的 S0。S4 原样两版均失败，三种修订方法均转人工。

已有 28 种认证双版组合，涉及三种元件配方。对五种不同夹具，共 28 × (7 × 4 + 5) = 924 种不同硬件与时序条件。S4 在其中对应 196 种，最优误差仍为 0.22589%。范围外的设计没有结论。九种固定答案都能覆盖 S0 到 S3，均无法满足 X。联合方法在这个小范围已饱和，适合作为回归。模型、跨板与真实设备表现均未知。

每批 24 次决策，20 份原生验收。两批原始记录逐字节相同。每一份通过静态验收的装配均执行 1,024 个数字码、65,536 项离散模拟条件和两组极值开关仿真。所有开关仿真读数与解析结果的最大绝对差为 1.36 × 10⁻⁸ VDD 以内。该差衡量两套计算的一致性，和电路的采样误差不同。

## 复查和制作工程

从仓库根目录运行。前三条无须 Docker。check 重新执行本地选择逻辑和记录中的裁决，信任锁定的原生输出。explore 独立重算有限空间。report 生成单文件离线报告。

```sh
uv run --frozen copperloop sampling check docs/evaluation/v61
uv run --frozen copperloop sampling explore docs/evaluation/v61
uv run --frozen copperloop sampling report docs/evaluation/v61 --out sampled.html
uv run --frozen copperloop sampling build S3 --mode keep --out initial
uv run --frozen copperloop sampling build S3 --out revised
uv run --frozen copperloop sampling verify S3 revised --image "$ENGINE" --out rechecked
```

build 默认联合搜索。若希望自选电路或替换程序，用 --custom 指定小于等于 8 KiB、仅有 design、sites 与 firmware 三个字段的 JSON 文件。前两项可取自导出目录的 monitor.json，最后一项是十六进制程序文本。A 和 B 各有一套 KiCad 工程，也可同时更换两份 sampler.hex。verify 要求两套静态文件逐字节匹配受控生成器。只在副本中用 KiCad 打开编辑，保留原始导出供复查。控制器不合规、超期或采样失败都不算通过。验收使用新目录，拒绝覆盖。

需要重新运行两批实验时，分别用两个新目录执行 screen。ENGINE 与 GUEST 的镜像要求沿用 [v58](../v58/README.md)，不可把含项目文件的原生镜像用于决策。此处只运行内置的受控程序。

```sh
uv run --frozen copperloop sampling screen docs/evaluation/v61 --image "$ENGINE" --guest "$GUEST" --out first
uv run --frozen copperloop sampling screen docs/evaluation/v61 --image "$ENGINE" --guest "$GUEST" --out second
uv run --frozen copperloop sampling compare docs/evaluation/v61 first second
```
