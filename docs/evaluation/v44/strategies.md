# v1.5.2 · 固定的一步自检策略

## 接口

```python
from copperloop.contrast import strategies
from copperloop.studio import probe

neighbors = strategies.variations(design)
preserved = strategies.choose(design, "keep")
closest = strategies.choose(design, "nearest")
report = probe.run(design, probe.standard())  # 只有调用方负责自测
directed = strategies.choose(design, "diagnose", report)
```

`design` 为规范的 `parts` 和 `tracks` 对象。`variations` 按上臂电阻、对地电容、可选下臂电阻排序，每件先减一档、后加一档，跳过不存在的相邻值。返回 2–6 份相互独立的设计副本。`choose` 返回 `{"design": ..., "reason": ...}`，输入不会被改写。变更限一件的 `value`，原件顺序、位号、引脚顺序、坐标与铜线均保留。

只接受两种网络。上臂从 `/LED_PWM` 接到 `/MON`，电容从 `/MON` 接地，分压版另并一只电阻到地。角色按端点和元件类别识别。TP101 为工单要求的观察点。设计格式、网络范围、策略名不合法分别抛 `ValueError`，代码为 `invalid_design`、`unsupported_network`、`unknown_strategy`。

## 规则与实验差异

- `keep` 原样保留，无需报告。
- `nearest` 无条件执行一次相邻档编辑。对每个合法相邻值计算新旧值之比与其倒数中的较大者，以整数有理数精确比较。取最小值，并列时依次优先上臂、电容、下臂，同一元件优先较低档。即使原稿已满足全部要求也执行，因此本组对应探索脚本的 `forced`。探索中的 `all_nearest` 与 `nominal_nearest` 另有失败触发条件，两者的修复和回归分母应与本组分开。
- `diagnose` 只接收调用方传入的 `probe.run` 报告。公开优先级、动作方向和边界停手规则与探索保持一致。取所有可见工况的失败项并集，按下表选第一项。若目标档位不存在则停手，不再选次优动作。

| 从高到低的失败项 | 唯一动作 |
|---|---|
| `short_ma` | 上臂电阻增一档 |
| `short_ctrl_gain` | 上臂电阻增一档 |
| `ctrl_gain` | 上臂电阻增一档 |
| `mon_gain` | RC 上臂电阻减一档，分压 RC 下臂电阻增一档 |
| `mon_t95_ms` | 电容减一档 |
| `mon_ripple_mv_pp` | 电容增一档 |

## 三个报告范围

分别取 `probe.standard()` 的全九组、仅 `[[100,1,"nominal"]]` 的九项检查，或九组工况删除 `short_ma` 和 `short_ctrl_gain` 后的七项检查。三种计划都保留其他公开阈值。正式实现增加对工况、限值范围、可见失败字段和报告状态的防护。去短路组由调用方生成删项计划，策略无需接触被屏蔽的读数。诊断不读取具体测量值、阈值余量、样本身份或邻居成绩，也不求解候选。

`diagnose_<gate>` 表示按该项编辑，`boundary_<gate>` 表示方向越界。其余保留原因包括 `missing_report`、`invalid_report`、`unresolved`、`no_failure`、`unhandled_failure`。任意可见未决项阻止修改。`incomplete` 且所选检查均通过时保留，不能把遗漏工况或短路测试视为通过。调用方负责把报告与原稿和计划指纹绑定，策略只检查决策所需字段，不验证测量真实性。

## 验证

`.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_contrast_strategies.py` 的 22 项测试通过。涵盖 238 组 RC 与 4,046 组分压 RC 的邻域及最近选择、四元件 24 种顺序、位号替换、引脚翻转、三种自检范围、未决和异常报告、目录边界及多项优先级。均为构造输入与规则验证，未调用独立终评、CAD、模型或外部服务。
