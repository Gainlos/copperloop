# 同一候选顺序下，哪种预检反馈更有用？

[冻结方案](PLAN.md) · [结果](summary.json) · [面板工程与无解证据](../v70/README.md) · [电气边界](../v69/README.md)

六张可行工单都用同一款九键面板。只回成败和提供反例从完全相同的第一稿起步，各有一次首稿通过。反例额外促成 M2 和 M4 的交付，无倒退。M2 的第一份反馈指出 K0 + K1 + K8 与 K0 + K2 + K8 都读作 001001111。程序据此在本地排除会重现相同冲突的接线。收到四个冲突后，第五次预检成功，累计跳过 14 份。M4 到第 12 次才成功。M5、M6 即使获得反例也用完预算。M7、M8 已另行证明无解，三组都选择转人工，不能据此给无解证明分。

| 确定性程序 | 首稿通过 | 修复 | 最终交付 | 合计预检 | 本地跳过 | 未解决且用完预检 |
|---|---:|---:|---:|---:|---:|---:|
| 只回成败 | 1 | 1 | 2/6 | 55 | 0 | 4 |
| 返回冲突动作 | 1 | 3 | 4/6 | 46 | 302 | 2 |
| 先在本地检查所有组合 | 6 | 0 | 6/6 | 6 | 0 | 0 |

每批 24 个独立容器会话。输入为键位对和任务说明，参与者带有公开求解原语。无网络和工程目录。宿主提供实际 stdio MCP，会话限制为 90 秒、12 次预检、6 次布线、1 次提交。预检只模拟理想读数。对最终 12 份交付，按硬件去重后独立执行 6 份原生测量，逐份核对键表。两批指纹相同。归档重建所有请求、反馈、本地跳过、提交与判定，复用已记录的测量。MCP 初始化通知无服务端响应，记录中的零字节占位不得计作发送包。

三组都由本地程序决策，没有使用大模型。联合求解改变了算法，额外计算量不相等。工单已用于开发，M5 与 M6 有相同结构。不能据此估算新产品成功率或模型收益。

## 使用自己的提案

以下各条命令都要求写入新路径。在 checkout 根目录执行。brief 输出位序、器件方向及预算。只需指定每个机械键对应的电气槽位和管方向。可自带 512 项键表和走线，省略时由工具生成。recover 可把一份完整模板还原成同格式的可改提案。下例先取已知通过的样板，替换 proposal.json 后可测自己的版本。

```sh
uv run --frozen copperloop panel brief M5
uv run --frozen copperloop ensemble export docs/evaluation/v70 M5 --out seed
uv run --frozen copperloop panel recover seed > proposal.json
uv run --frozen copperloop panel render M5 proposal.json --out my-board
uv run --frozen copperloop panel preview M5 my-board
uv run --frozen copperloop panel grade M5 my-board --out receipt.json
uv run --frozen copperloop panel verify M5 my-board --receipt receipt.json --sha256 "$TRUSTED_PIN"
uv run --frozen copperloop panel serve M5 --out mcp-board
```

接收器读取原理图、PCB、库、BOM 和头文件等 11 项，重建并逐字节核对。只支持 Chord 生成格式，另存、修改 UUID 或注释均可能被拒绝。preview 只描述设计。grade 在指定本地镜像中重新做 KiCad、铜连接和 ngspice 检查，回报摘要须单独保存。verify 只检查受信摘要和回执与目录的绑定，不能替代重测。grade 和 verify 结果未通过时返回 2。在另一轮本地验收，M5 样板的 154 次观测通过。把键表第 511 项改成 1 后，两档都将空闲误读为 K0，原生拒收。

serve 为单用户本地 MCP 进程。依次使用 brief、probe、route、submit，最后按布线票据写出工程。提交独立于验收。进程重启会重新计算预算，因此该交互入口仅用于开发。drill 使用宿主锁定的隔离过程。

```sh
uv run --frozen copperloop panel check docs/evaluation/v71
uv run --frozen copperloop panel report docs/evaluation/v71 --out panel.html
uv run --frozen copperloop panel inspect docs/evaluation/v71 M2 --arm counterexample
uv run --frozen copperloop panel drill docs/evaluation/v71 --out runs/panel-repeat
```
