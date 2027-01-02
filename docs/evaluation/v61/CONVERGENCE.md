# v1.7.3 开关采样的独立交叉复核

全部使用自建合成电路和 ngspice 44.2。下列八个失败均在同一离线镜像回放后复现，再用最终配置确认。各次实验始终以每次读窗末端 P、H 两个电压的最大绝对差不超过 **2×10⁻⁶ VDD** 为准。首读即使丢弃也检查。原有失败和修复后的复测不能合并计为独立样本。

## 复验输入与原始问题

表中行号从 0 起。A 为最初四个合成例，B 为另 24 个压力例，其中 B21、B23 取自两次全过程枚举的最小阈值裕量见证，固定阈值为 [0.15, 0.47, 0.79]。B 组列出的是从 ngspice 日志读取的失败时刻，包含 2 ns 的激励原点偏移。初版运行器因进程返回码为 0 且轨迹中断，报告了 trace_window。复核日志才确认具体原因是 `doAnalyses: TRAN: Timestep too small`，故最终运行器先检查诊断并标为未决。中断运行不得填入模拟误差。

| 样例 | 初测 | 最终配置最大差 / VDD |
| --- | --- | ---: |
| A1 | 2.114361011940069e-6，单次 1 µs 窗，超差 | 2.793148981550253e-7 |
| A3 | 2.7856356145661287e-6，两次 1 µs 窗，超差 | 3.749016300180763e-7 |
| B0 | 1.002 µs，首次闭合时步长不足 | 1.0216735968349155e-7 |
| B8 | 2.002 µs，首次闭合时步长不足 | 2.4897795414258184e-7 |
| B9 | 1.002 µs，首次闭合时步长不足 | 1.346089906206771e-11 |
| B12 | 1.002 µs，首次闭合时步长不足 | 1.1082350981350686e-8 |
| B21 | 40.002 µs，首次闭合时步长不足 | 7.638695120881778e-9 |
| B23 | 40.002 µs，首次闭合时步长不足 | 6.323036094713075e-9 |

- A 组初测的第二行是 `.options reltol=1e-9 abstol=1e-15 vntol=1e-12 method=gear maxord=2`。两只开关为 `vt=0.5 vh=0`。中间试验中，把 A1 改用 trap、trtol=1、chgtol=1e-17，其余条件同初版，也在 1.002 µs 遇到步长不足。
- B 组初测的第二行是 `.options reltol=1e-9 abstol=1e-13 vntol=1e-10 trtol=1 chgtol=1e-17 method=trap maxord=2`，两只开关为 `vt=0.47 vh=0.02`。四个 A 组样本在这一配置通过，B 组仍有 6/24 在预充 H=0 时求解中断。
- 最终统一为 `.options reltol=1e-9 abstol=1e-15 vntol=1e-12 trtol=1 chgtol=1e-12 method=trap maxord=2`，两只开关为 `vt=0.5 vh=0`。不根据结果自动换参数。A 组 4/4，B 组 24/24，最大差见 A3。与 B 组相比同时调整了开关参数、电荷截断及各电量容差，本试验不能单独归因于某一个参数。

下列 JSON 数组为可重建输入。shape、三个电阻的 kΩ 值与电容 pF 构成 design。schedule 使用 工单中的六字段。samples 是节点方程参考输出，顺序为读窗 1、可选读窗 2，每行为 [P, H]，均除以该例实际 VDD。保留当时的双精度结果，生成网表完全不使用这些参考值。

```json
[
{"label":"A1","profile":"balanced","design":["shunt",47,100,82,100],"extra_pf":0,"id":"c0000","before":"11","after":"01","pre":0,"schedule":{"hold_pf":100,"ron_k":10,"wait_us":1,"window_us":1,"gap_us":1,"reads":1},"samples":[[0.27292400975015857,0.21570904632828558]]},
{"label":"A3","profile":"balanced","design":["shunt",47,100,82,100],"extra_pf":10,"id":"c0000","before":"01","after":"01","pre":1,"schedule":{"hold_pf":100,"ron_k":10,"wait_us":1,"window_us":1,"gap_us":50,"reads":2},"samples":[[0.4761943283602922,0.6322306826913733],[0.35691769289954817,0.438930617892533]]},
{"label":"B0","profile":"balanced","design":["shunt",10,10,10,100],"extra_pf":0,"id":"c0881","before":"11","after":"10","pre":0,"schedule":{"hold_pf":1,"ron_k":1,"wait_us":1,"window_us":1,"gap_us":8,"reads":2},"samples":[[0.3346391626090125,0.3346420044659184],[0.33361873739998077,0.3336187390797872]]},
{"label":"B8","profile":"balanced","design":["shunt",15,27,680,330],"extra_pf":8,"id":"c1705","before":"11","after":"10","pre":0,"schedule":{"hold_pf":48,"ron_k":2,"wait_us":2,"window_us":1,"gap_us":8,"reads":2},"samples":[[0.6932214905834679,0.6948475257717807],[0.6419409801544939,0.6421936738846911]]},
{"label":"B9","profile":"headroom","design":["isolated",15,27,680,330],"extra_pf":9,"id":"c1808","before":"01","after":"00","pre":0,"schedule":{"hold_pf":2,"ron_k":1,"wait_us":1,"window_us":1,"gap_us":8,"reads":2},"samples":[[0.30710519421955546,0.30710813332442183],[0.2941613728671237,0.29416418809506106]]},
{"label":"B12","profile":"balanced","design":["shunt",2200,2200,2200,470],"extra_pf":12,"id":"c0069","before":"11","after":"10","pre":0,"schedule":{"hold_pf":100,"ron_k":1,"wait_us":1,"window_us":1,"gap_us":8,"reads":2},"samples":[[0.31997171691189014,0.3200192998970887],[0.3155549775702405,0.31560338674944854]]},
{"label":"B21","profile":"balanced","design":["isolated",47,100,82,100],"extra_pf":6,"id":"c1654","before":"00","after":"11","pre":0,"schedule":{"hold_pf":12,"ron_k":1,"wait_us":40,"window_us":32,"gap_us":8,"reads":2},"samples":[[0.8742042385074148,0.8741904052766308],[0.8917888960745556,0.8917875942981108]]},
{"label":"B23","profile":"headroom","design":["shunt",100,220,1000,150],"extra_pf":6,"id":"c1638","before":"00","after":"11","pre":0,"schedule":{"hold_pf":12,"ron_k":1,"wait_us":40,"window_us":32,"gap_us":8,"reads":2},"samples":[[0.9079599880721345,0.9079512799680954],[0.9177827394832341,0.9177821852336472]]}
]
```

重建单行时，可用以下代码。row 为表中一个 JSON 对象。源工况的 2,048 个组合仅调用 v58 的公开合成夹具。

```python
from copperloop.multiplex import nodal


def make_case(row):
    corners = nodal.corners(row["profile"], row["design"], row["extra_pf"])
    case = {name: row[name] for name in ("before", "after", "pre", "schedule", "samples")}
    case["corner"] = next(v for v in corners if v["id"] == row["id"])
    return case
```

## 测量边界

- 获取实际电压源和元件参数后，在独立直流工作点用预充开关将 H 接前一路电平，P 保持原 AB 稳态。1 ns 时断开预充，2 ns 时转换 AB。首次读窗前与间隔中 H 均悬空。开关关断电阻为 10¹⁸ Ω，控制边沿宽 0.2 ps，采集时采用实际 Ron。测量在每个关断边沿开始前完成，不使用插值、拟合或预测初值。
- 记录单位为 s 和 V。每行保存 time、sentry、两路驱动、预充源、预充门控、采集门控、P、H。瞬态最大步长 20 ns。初态按独立戴维南等效复核。窗口不全、激励不符、时间步失效、预充或保持异常均为 unresolved。超出固定比较容差为 disagreement。disagreements 是从零开始的案例索引，允许同一角点重复。
- `audit(cases,result)` 可脱离引擎重建每个网表及指纹、按采样时刻回放 SI 观测并重算偏差。证据来源仍由宿主冻结。复验只证明所列数字模型在指定工况下的相容性，未验证实物或连续范围。
- `test_sampling_switch.py` 含 54 项测试。宿主离线 53 项通过、1 项仅适用于带引擎的 Linux 环境。受限只读、断网、单 CPU、1 GiB、非 root 镜像中 54 项通过，另外两组合成探针各自通过。该组原生输入与上述探针有重复。
