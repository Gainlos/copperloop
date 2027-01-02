# 只给测量值，能换对几颗？

[下一轮计划](../TRANSFER.md) · [规则](PLAN.md) · [冻结接口](protocol.json) · [成绩](study.json) · [原始通信与交付凭证](sessions.json.gz)

先固定[通用客户端](../../../src/copperloop/blindprobe/participant.py)再打开下一款产品的参赛说明。它仅看到六组有序档位、默认位置、允许改动数与八项余量。工程适配器保留了物料范围和测量方法的专业知识。这里仍使用[开发工单](../v85/README.md)，不声称测试未见电路。客户端不读产品身份、器件位号、电路公式、方案列表或判分函数。

| 程序 | 可行单最小交付 | 未完成的可行单 | 全部预览 | 用完预算且未交付，含超界 |
|---|---:|---:|---:|---:|
| 原样检查 | 2/9 | 7 | 0 | 0 |
| 固定种子不放回抽样 | 2/9 | 7 | 160 | 10 |
| 邻近搜索 | 6/9 | 3 | 137 | 6 |
| 单轴线性估计 | 6/9 | 3 | 136 | 6 |

- 三张超界单都没有被放行。无证据的暂缓不算修复，也不算无解证明。另九张中，所有提交均满足条件并达到最少修改数。表中预览不含原件读取。每单限 16 次，首次合格时若改动数大于一，可继续找更少的改法。
- 邻近搜索优先探测当前越界程度最低点附近的档位。线性估计先向每个变量正负各试一档，再从近邻两个单轴测量点外推，把各变量变化相加。两者均按初始余量绝对值缩放。抽样只使用一个可复现顺序，不能推广到随机期望。
- 邻近组额外解决 B02、B03，线性组额外解决 B09、B12。共同解决 B01、B05、B06、B08，都没解决 B10。B02 直到第 16 次才交付，B12 在线性组第 12 次测到合格解。两种方法事后取并集有 8/9，但会增加预算且依赖事后选择，未当作第三种算法计分。
- 两个相反顺序的批次各 48 个独立容器，除耗时外无差异。无超时或运行错误。按有序档位从零重建请求，独立标量计算每次余量。实际导出六种不同工程，逐一重读全部文件和物料。文件指纹与[上一轮双版本原生复验](../v86/README.md)相同，本次明确复用原生记录，未重跑 KiCad。原有 USB-C 孔距错误仍在。无付费调用。

## 复核

```sh
uv run --frozen copperloop blindprobe check docs/evaluation/v87
uv run --frozen copperloop blindprobe inspect docs/evaluation/v87 B02 walk
uv run --frozen copperloop blindprobe export docs/evaluation/v87 "$PROJECT" --out exported
uv run --frozen copperloop blindprobe run docs/evaluation/v87 --out first
uv run --frozen copperloop blindprobe run docs/evaluation/v87 --reverse --out second
uv run --frozen copperloop blindprobe compare docs/evaluation/v87 first second
```

前两条只读档案。导出需[扩展坞工程副本](../v81/README.md)，运行需相同[最小镜像](../v50/README.md)。compare 只核对这组冻结程序的重放，不接纳域外任意提交。
