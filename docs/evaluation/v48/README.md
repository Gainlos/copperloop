# 工具已经改稿，客户端没收到回执

同一份公开的 [PWM 首稿](../v42/README.md)做了十次演练。22 个真实 stdio MCP 子进程接收 57 次业务发送和 28 次额外协议探测。12 次中途退出后，服务端提交了 46 项，客户端确认 45 项。一项结果仍然未知，按计划留给人工核对。所有扣次都是本地工具预算，没有模型请求。

| 情况 | 会话 | 宿主结果 |
|---|---:|---|
| 正常流程，执行前、提交前、提交后中断，混合中断，业务拒绝、自测和封存后丢失回执 | 8 | 完成独立验收，等待人工批准 |
| 未进行自测就封存，回执丢失 | 1 | 原生检查通过，仍阻止审批 |
| 同一编辑已提交，三次发送都未收到确认 | 1 | 只改稿一次，禁止继续发新操作，未生成审查副本 |

[执行计划](PLAN.md) · [逐项汇总](summary.json) · [实际请求、已确认结果与中断观测](measurements.json)

九次原生验收均与同一份公开低通方案相符。它们是同一设计的重复操作。每次均从开发副本出发，未修改原始工程，未签发批准。离线复核会按计划重建每笔预占、响应摘要、输入版本、剩余次数和审查状态。进程退出和原生验收使用已记录的观测，离线复核无法证明当时进程确实退出过。重新执行需要本机 Docker、KiCad 10.0.8、ngspice 44.2 和 v42 准入的本地开发工程。

## 使用

```sh
copperloop recover check docs/evaluation/v48
copperloop recover exercise docs/evaluation/v48 --image "$IMAGE" --out runs/new-recovery
copperloop recover new docs/evaluation/v42 --initial initial.json --out runs/session
copperloop recover serve runs/session --session "$SESSION"
```

初始化返回随机会话指纹。请用该值设置上面的 SESSION。初始 head 与 session 相同。省略 initial 可从空扩展开始。工具仍为 [v43 的八项操作](../v43/mcp.md)，每个工具另接收 session、previous 和 op_id。previous 是上一次经外部确认的 head，op_id 为调用方在该会话生成的唯一标识。单次命令可用 `copperloop recover call runs/session request.json --session "$SESSION"`，请求文件含三个元数据字段、tool 和 args。可用 `recover status` 加 `--session` 和 `--head` 核对已知结果。

1. 客户端用 `Client.prepare` 生成请求，每次 `send()` 先预占一次发送机会。用 `checkpoint.save` 存储新快照，再将返回的最新摘要保存在会话目录外的可信位置，成功后才发送。发送前崩溃也会占用这次机会。
2. SQLite 事务同时记录请求和完整回执。宿主重新执行可复算的本地草稿操作来验证历史。只有相同会话、编号、规范参数和前序指纹的最新操作可以取回同一回执。过时操作、同号异参和错误字段均不入账。版本过旧的有效编辑会记录一次业务失败。
3. 若回应丢失，使用外部摘要调用 `checkpoint.restore`，重发同一请求。禁止根据待恢复文件重新计算可信摘要。确认后由 `Client.accept` 检查序号、摘要、状态和预算，再保留新的外部检查点。三次发送均未确认就停止。
4. 仅封存后可以执行 `copperloop recover project runs/session --session "$SESSION" --head "$HEAD" --out runs/projection`。使用返回的 studio_head 和独立副本进入 [studio stage 与审批流程](../v43/README.md)。会话本人没有审批工具。

## 适用边界

单写者需保管最新可信摘要。数据和摘要一起回滚、对宿主有写权限的其他程序、物理掉电或远端身份认证不在本次试验内。仅对可重算的本地草稿操作验证重复投递时的结果。向外部系统执行有副作用的操作需要对方提供独立的去重或事务支持。演练不涉及这种操作。
