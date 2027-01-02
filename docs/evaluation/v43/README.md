# v1.5.1 · 可恢复的工程变更会话

**一份自测全绿的设计漏掉了输出走线。另一份设计本身合格，但只测了标称点。** 两份都被拦截，原因不同。第一份原生物理检查失败，第二份缺少完整自测证据。把提交、审批和交付分开记录，才能追到问题所在。

[工单](../v42/BRIEF.md) · [八种脚本](PLAN.md) · [几何查询](survey.md) · [独立自测](probe.md) · [MCP 接口](mcp.md) · [结果](summary.json) · [审批与交付指纹](measurements.json)

八次开发演练都通过真实 stdio MCP 客户端发出请求，每次主动关闭一次服务，带着上次返回的会话指纹重启。累计 16 个进程、79 次已记账调用。每次故意使用一次过期版本，全部拒绝且扣掉一次预算。没有超出八项权限。所有脚本都使用公开的既有设计，已知修订参数，未调用模型。这些结果验证交互和工程变更控制，无法反映模型自主设计能力。

| 演练 | 独立验收提交 | 宿主决定 | 导出副本 |
|---|---|---|---|
| 修改 39 kΩ 为 47 kΩ | 通过 | 采纳 | 通过，回滚后恢复原纹波故障 |
| 从原件新增分压电路 | 通过 | 采纳 | 通过，回滚后恢复未扩展的原件 |
| 明确拒绝 | 通过 | 拒绝 | 保留初稿 |
| 授权到期 | 通过 | 过期 | 保留初稿 |
| 仅测标称条件 | 通过 | 证据不足 | 保留初稿 |
| 断开输出走线 | 物理失败 | 原生预检阻止 | 保留初稿 |
| 电容过小 | 电气失败 | 自测失败 | 保留初稿 |
| 审查后替换输入 | 通过 | 初稿已过期 | 未产生决定或导出 |

初稿为已有纹波故障的扩展，唯独新增分压电路从未扩展原件开始。正式验收的 8 份提交、7 份导出、2 份恢复副本，合计 17 份记录均与相应 [v42 对照](../v42/README.md)的完整分项指纹吻合。恢复后的初稿依然可能不符合工单。恢复原件时缺少扩展，按该工单应判交付不完整。

## 离线复核

```sh
uv run --frozen copperloop studio check docs/evaluation/v43
uv run --frozen copperloop studio plan
```

第一条核对固定的八份脚本、测试方案、变更摘要、审批有效期、导出与回滚回执，重算自测并对照 v42 的原生记录。它信任已存储的几何查询和原生执行指纹。第二条打印公开自测计划。完整复跑需要本地镜像、Docker 和开发板原件，详情见[原生运行说明](../v42/README.md)。此前没有获取 SNS07 时才需要第一条联网命令。每次提供未使用过的新目录。

```sh
uv run --frozen copperloop filter sources docs/evaluation/v41 --fetch
uv run --frozen copperloop studio exercise docs/evaluation/v43 --image copperloop-kicad --out runs/studio-exercise
```

复跑产生新的随机会话、时间戳和批准指纹。查看输出目录各演练的 `record.json`、`submitted.json`、`delivered.json` 及适用时的 `restored.json`。分项比较基于相同镜像中的原生输出。所有演练仅操作测试副本。

## 建立自己的会话

宿主选择工程与路径。首次会话可省略 `--initial`，也可传入一份[工单格式](../v42/BRIEF.md)的设计 JSON 作为起点。后续审查和决定须使用同一份实时输入。保存每次返回的 `head` 到工作目录以外。下例的 `HEAD_SHA`、`APPROVAL_SHA` 是宿主留存的指纹变量。

```sh
uv run --frozen copperloop studio new docs/evaluation/v42 --out runs/session
uv run --frozen copperloop studio serve runs/session --head "$HEAD_SHA"
```

将第二条命令设为本地 MCP 客户端启动命令。也可逐次用 `studio call runs/session request.json --head "$HEAD_SHA"` 发送单个 JSON 请求，例如 `{"tool":"anchors","args":{}}`。两种入口共享会话与 32 次工具预算。协议层拒绝的请求没有进入会话。合法工具调用中的版本冲突、参数错误会占用一次调用。每次替换或改值后都须重新自测。最后调用 `submit` 封存，工具不接受路径也没有批准权限。

```sh
uv run --frozen copperloop studio status runs/session --head "$HEAD_SHA"
uv run --frozen copperloop studio stage docs/evaluation/v42 runs/session --head "$HEAD_SHA" --image copperloop-kicad --out runs/review
```

宿主检查 `runs/review/proposal.json`。这里包含元件变化、走线前后对比、BOM、九工况自测和原生物理预检。默认 900 秒后授权失效。计入截止时间的是重新检查后的决定时刻。明确采纳后才用 `--accept`，拒绝使用 `--reject`。以下每条导出命令均写到新的路径。只有已采纳决定才能恢复。

```sh
uv run --frozen copperloop studio decide docs/evaluation/v42 runs/session runs/review --head "$HEAD_SHA" --image copperloop-kicad --approval "$APPROVAL_SHA" --accept --out runs/approved
uv run --frozen copperloop extend verify docs/evaluation/v42 runs/approved --image copperloop-kicad --out runs/grade
uv run --frozen copperloop studio revert runs/review --approval "$APPROVAL_SHA" --out runs/restored
```

## 边界

本地会话指纹用于核对内容，不能认证操作者身份。没有外部留存的 `head`，`status` 仅能检查现有历史的内部一致性。审批使用独立指纹，设计或会话变化都需要重新审查。执行目录应由可信宿主管理。会话不提供任意脚本、本机路径或外部网络工具。接口暴露范围不能约束同时拥有宿主 shell 权限的进程。既有审批副本保留上游文件及许可，不要随测试报告发布。独立评测直接取被测程序封存的候选，不允许宿主替换答案。
