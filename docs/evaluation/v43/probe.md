# v1.5.1 · Agent 侧被动电路自测

该接口仅回答提交计划中的电气问题。输入是用户提出的连接关系和预期约束。即使 `status == "clean"`，仍需要独立核对原生工程、实际连通性、器件、BOM、布线和最终功能。空 `tracks` 也可以做电路预估。

## 直接调用

```python
from copperloop.studio import probe

# design 是公开工单格式的 {"parts": [...], "tracks": [...]}。
probe.validate(design)
plan = probe.standard()
result = probe.run(design, plan)
print(result["status"], result["coverage"])
for row in result["rows"]:
    if row["failed"] or row["unresolved"]:
        print(row["condition"], row["failed"], row["unresolved"], row["values"])
```

`validate` 只检查工单形状、值域、名义网络、内部节点、坐标及走线预算。成功返回 `None`，失败统一抛出 `ValueError("invalid_design")`。没有写文件、执行脚本、调用外部工具或改动提案。`run` 对无效计划或设计返回 `invalid`。`standard()` 每次创建一份新的全项计划，可以直接修改副本。

## 自定义计划

只允许 `conditions` 和 `limits` 两个字段。以下为只看标称增益和故障保护的局部计划。

```json
{
  "conditions": [[100, 1, "nominal"]],
  "limits": {
    "mon_gain": [0.82, 1],
    "short_ctrl_gain": [0.19, 0.205],
    "short_ma": 0.12
  }
}
```

- `conditions` 可写 `"all"` 或 1–9 个不重复的 `[源阻 Ω, MON 负载 MΩ, 工艺]`。电阻、负载使用整数。`[0 或 100, 1 或 10, "low" 或 "high"]` 构成八组。`low` 为全部新增 R × 0.99、C × 0.80，`high` 为 R × 1.01、C × 1.20。另有唯一的标称组 `[100,1,"nominal"]`。旧支路不随工艺改变。
- `limits` 取下表字段的非空子集。上下限用递增数组，最大值用单一数值。禁止未知字段、重复工况、布尔数值、无穷或 NaN。执行时不接收代码、公式、外部路径或脚本。
- 只要少测一个字段、一个工况或放宽一项限值，全部所选指标通过也只会得到 `incomplete`。若所选指标已有明确失败，优先报告 `issues`。省略的项目不会自动补跑或推断。

| 字段 | 公开要求 | 可设范围 |
|---|---|---|
| `ctrl_gain`、`short_ctrl_gain` | [0.190, 0.205] | 两端均在 [0, 1] |
| `mon_gain` | [0.82, 1.00] | 两端均在 [0, 1] |
| `ctrl_t95_ms`、`mon_t95_ms` | 35、22 | 0 至 60000 ms |
| `ctrl_ripple_mv_pp`、`mon_ripple_mv_pp` | 1.3、12 | 0 至 6600 mVpp |
| `mon_step_v` | [−0.05, 3.35] | 两端均在 [−3.3, 6.6] V |
| `short_ma` | 0.12 | 0 至 3.3 mA |

## 结果解释

| status | passed | checks_passed | 含义 |
|---|---|---|---|
| `clean` | true | true | 完整计划全部满足，包括用户主动收紧的限值 |
| `issues` | false | false | 至少一项明确违反所选限值，其他未决项保留 |
| `incomplete` | null | true | 所选项均通过，但缺工况、缺字段或放宽门槛 |
| `unsupported` | null | null | 无明确失败，存在未决测量 |
| `invalid` | null | null | 输入不合法，未运行 |

`coverage` 包含 `missing_conditions`、`missing_limits` 和 `relaxed_limits`。`rows` 按输入工况顺序列出 `condition`、`values`、`failed` 和 `unresolved`。`limits` 给出本轮实际门槛，`errors` 记录问题，`limitations` 保留边界。读数保留小数点后八位，距所选边界 10⁻⁸ 个当前显示单位内标记 `threshold_resolution`。直流参考不为正或过小时，t95 无法定义，记 `no_positive_reference`。数值异常或缺项记 `network_unresolved`，该工况不计通过。

## 方法与限制

公开开发板模型假设驱动 0–3.3 V，CTRL 已有 10 kΩ 串联、2.49 kΩ 与 4.7 µF 并联接地，另挂 1 MΩ 仪表。对每个有效 R/C 网络独立建立导纳与电容矩阵，同时求原支路和新增端口。直流正常与短路分别求解，短路时钳位 MON 为零，取该节点的净电流绝对值。标称值和精确储能模型只用于筛查。

阶跃从零储能出发，采用理想边沿。使用两种矩阵的正定组合分解动态模态，分离纯代数节点和浮置储能节点。对最多七个未知量的指数和寻找驻点，在单调区间上二分，取最终进入 ±5% 带的时间，同时检查 MON 峰、谷。64 个最慢时间常数后检查剩余尾项。20 kHz、50% 占空比 PWM 按交替边沿叠加得到周期稳态，包含半周内部极值。该方法与有限边沿、有限时间窗的瞬态仿真可能有差异，尤其在直通、电荷耦合、极慢响应和门槛附近。

模型仅使用公开工程假设与元件表。未验证主动级、光学行为、生产偏差、短路尖峰、非线性器件或 CAD 制造质量。执行路径只用标准库、NumPy 及 `extension.schema` 的公开数据和纯坐标函数，避免通过完整校验入口加载历史判定依赖。每次最多 9 工况 × 9 读数。

## 验证

`tests/test_studio_probe.py` 当前 45 项通过。覆盖简单分压解析解、双极点 RC 梯形网络、内部极值、非单调启动、多阻多容串并联、浮置节点、近阈值和缺失数据。三种网络在九工况下各选四个频率，以直接复数节点求解交叉核对两个端口。另以独立 Python 进程检查执行完整自测后的导入范围。仅使用构造网络。
