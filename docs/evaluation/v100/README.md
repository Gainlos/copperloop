# 从工程读回到隔离测量

[固定案例](PLAN.md) · [协议](protocol.json) · [会话](sessions.json.gz) · [原生结果](study.json)

[此前的自测](../v99/README.md)使用参数模型。本次先保存工程，再核对料号、BOM、图、板、端点与未改动的结构。宿主把读回的阻值带入工况模型。客户端没有文件权限，只看到读数，不能访问完整端点表。三个程序均通过真实 MCP 逐步请求测量。完成 72/72 次会话，每次 1 份说明、16 次测量和 1 次提交，共 1,296 次调用。两批的 36 对会话测量轨迹相同，与上轮离线记录完全一致。没有模型推理。

| 每批 12 例 | 整份漏放 | 漏诊的要求 | 案例 |
|---|---:|---:|---|
| 固定抽样 | 1 | 3 | B03.022 短路识别、B01.407 电压上限、B04.153 恢复 |
| 成对覆盖 | 0 | 2 | B01.407 和 B04.153 已因其他问题被拒绝 |
| 主动差分 | 0 | 0 | 三项均被测出 |

B03.022 的短路识别要求在第 7 和第 10 次分别由成对覆盖和差分组检出。这里只复现已知反例，不能由此给出方法总体排名。

六份手柄子板和五份扩展坞实存工程覆盖 12 个工单。每份以 KiCad 9.0.8、10.0.8 各重新填铜一次，检查 ERC、DRC、网络连接、图板一致性和生产文件导出。手柄零错误。扩展坞 9 版零错误，10 版仍有八个原始孔距错误，逐项按原生回执核对，没有新增；另有 74 条封装差异与四条悬空走线警告。原生工具验证结构。局部电路行为仍基于简化测量，不能作为生产或硬件验收。

## 重放

```sh
uv run --frozen copperloop probework check docs/evaluation/v100
uv run --frozen copperloop probework inspect docs/evaluation/v100 B03.022 adaptive
```

check 核对静态归档并重放每条调用，复算所选 12 例的端点见证。需要重新生成时，使用 [v89](../v89/README.md) 第三个夹具项目目录 LEVER、[v81](../v81/README.md) 自有项目目录 DOCK、固定的公开输入与离线容器。下列输出路径须为新目录。仅带 `--native` 的步骤重新调用 KiCad。

```sh
uv run --frozen python -m ci.probework LEVER DOCK BOARDS
uv run --frozen python -m ci.probework LEVER DOCK BOARDS --native NATIVE
uv run --frozen copperloop probework run docs/evaluation/v100 BOARDS LEVER DOCK FIRST
uv run --frozen copperloop probework run docs/evaluation/v100 BOARDS LEVER DOCK SECOND --reverse
uv run --frozen copperloop probework compare docs/evaluation/v100 FIRST SECOND NATIVE
```
