# C7 本地工单服务

[计划](PLAN.md) · [两批之一](measurements.json) · [独立重复](repeat.json) · [前一版](../v67/README.md)

**双站分版许可撤销后，规则客户端只需两次操作就能转人工。** 一次查询许可，一次重新提交。恢复原许可还需要新的验收与批准。原来的工程字节完全相同，旧批准仍被拦截。MCP 只提交草稿，审批由宿主操作。在演练里，模拟宿主按预设脚本做决定。

| 每批工单 | 过程 | 写操作计数 | 原生验收次数 | 已拦截的负例 |
|---|---|---:|---:|---:|
| 左站 | 两进程竞争，断线后第三进程重发，续作并交付 | 4 | 2 | 2 |
| 双站 | 分版 → 撤权并转人工 → 恢复并重新分版 | 10 | 3 | 8 |
| 低功耗站 | 检查合格后用户拒绝 | 4 | 1 | 1 |
| 撤回 | 提交左站草稿后撤回 | 4 | 0 | 2 |

每批 6 个草稿周期，22 次操作，13 个拦截检查均符合预期。原生验收共 6 次，每次一个或两个工程，共 9 个工程次、18 个负载次。实际只有 2 份不同的比较器工程。交付 2 张工单，拒绝与撤回分别 1 张。拦截数不含并发冲突、过时回复和未知工具。重发试验在提交后断开并再次发送同一请求，未注入操作系统级网络故障。两批去除随机标识、路径和时间后逐字节一致。证据去重不将相同结果视作不同设计。档案中的检查次数依据已冻结的执行程序和回执，不提供独立的运行时证明。

## 本机使用

安装 wheel 或从仓库根目录运行。以下在新建的私有目录使用自建样例。init 要明确设置全部初值，未选中的站点和许可只在相应条件下使用。permit 是对宿主已记录许可的一次查询，不能授予权限。没有许可时应选择 deny。

```sh
mkdir -m 700 desk
uv run --frozen copperloop orders init desk/order.db --scope both --station left --permit deny
uv run --frozen copperloop orders propose desk/order.db
uv run --frozen copperloop orders status desk/order.db
uv run --frozen copperloop orders amend desk/order.db permit allow --epoch 1
uv run --frozen copperloop orders propose desk/order.db
uv run --frozen copperloop orders status desk/order.db
```

propose 使用本地规则客户端。另一个选项是仅将 `copperloop orders serve desk/order.db` 的 stdio 管道交给调用者。客户端调用 brief 和 resume 后，使用最新 cursor 和唯一 request 操作 scope、station、permit、select_parts、submit。每个变更操作传入前一轮 cursor。每个版本最多 10 次写入尝试。已接受的请求在回执仍为最新时可重放，同号异参返回 collision。有后续事件只返回 recorded。不同请求争同一游标，后到的收到 conflict。条件重写只使该来源的证据失效。所有批件失效，已知的选型仍可用。审批与导出工具从未注册到 MCP。

```sh
image=$(docker image inspect --format '{{.Id}}' copperloop-local:overnight-025)
uv run --frozen copperloop orders inspect desk/order.db --epoch 2 --image "$image"
```

需有可信且兼容的本机镜像。查看输出的装配编号、各站结果、过期时间、整包指纹与审批指纹。检查未决不得批准。操作人员作决定时，单独提供此次记录的 approval 值。默认 900 秒有效。以下三种操作互斥，APPROVAL 表示已核对的完整指纹。

| 操作 | 命令 |
|---|---|
| 同意并复核、导出新副本 | `copperloop orders approve desk/order.db --approval "$APPROVAL" --out desk/delivery` |
| 拒绝已验收的草稿 | `copperloop orders reject desk/order.db --approval "$APPROVAL"` |
| 撤销整单 | `copperloop orders withdraw desk/order.db --epoch 2` |

导出成功后用 `copperloop orders verify desk/order.db --approval "$APPROVAL" --out desk/delivery` 离线核对回执、全部文件与料号。原理图、板、工程、BOM、符号和封装库按站点分别存放。新副本不能覆盖原目录。审批会重新进行原生验收，verify 只读已保存的证据。

## 重演与边界

```sh
uv run --frozen copperloop orders check docs/evaluation/v68
uv run --frozen copperloop orders report docs/evaluation/v68 --out orders.html
uv run --frozen copperloop orders drill docs/evaluation/v68 --out runs/new-desk
```

前两条重建工程并离线复核证据。drill 需要归档指定的本地镜像，对新建的四张模拟工单执行真实 stdio 和原生检查，包含临时交付目录的文件互换与还原。任何外部订单均不得用于 drill。运行不调用付费模型。所有任务是公开的开发回归，不提供新的模型结果或实物可靠性证据。

服务面向可信的单机单订单数据库。文件校验和与程序指纹可检出指定变更，不提供用户认证、抵御本机管理员篡改、数据库回滚或跨机一致性保证。不要把数据库、审批材料、宿主命令权限交给不受信的调用者。长耗时检查在事务外执行，提交前核对当前版本。领取导出权后写入中断会留在 claimed 状态，不可再次领取。没有 exported 状态及相应回执的残件必须隔离，需由宿主撤销或发起新版本。已交付副本不可远程撤回。[专门测试](../../../tests/test_orders_desk.py)还覆盖写出中改站、时钟回退、程序变化、双人同时批准、写盘错误和事务回滚。时间检查使用本机时钟。
