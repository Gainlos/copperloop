"""Placement briefs. All dimensions and budgets are benchmark assumptions in mm."""

from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Rect = tuple[float, float, float, float]
LIMIT = 3


class Pose(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    ref: str = Field(pattern=r"^[A-Z]{1,3}[0-9]{1,3}$")
    x: float = Field(ge=-1000, le=1000)
    y: float = Field(ge=-1000, le=1000)
    angle: Literal[0, 90, 180, 270]

    @model_validator(mode="after")
    def precision(self):
        if any(round(v, 6) != v for v in (self.x, self.y)):
            raise ValueError("Use up to six decimal places in mm")
        return self


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placements: list[Pose] = Field(min_length=1, max_length=10)

    def check(self, task):
        if sorted(p.ref for p in self.placements) != sorted(task.refs):
            raise ValueError("Submit every movable reference exactly once and no fixed parts")


@dataclass(frozen=True)
class Link:
    pin: str
    target: str
    max_span: float
    max_route: float


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    prompt: str
    window: Rect
    start: tuple[tuple[str, float, float, int], ...]
    links: tuple[Link, ...]
    balance: float | None = None
    routed_balance: float | None = None
    profile: str | None = None
    board: str = "stm32"
    edge_mm: float = 0.5

    @property
    def refs(self):
        return [item[0] for item in self.start]

    def initial(self):
        return Plan(placements=[Pose(ref=r, x=x, y=y, angle=a) for r, x, y, a in self.start])


TASKS = {
    t.id: t
    for t in (
        Task(
            "P1",
            "单颗电容",
            "把 C13 的 1 脚靠近 U2 的 31 脚，缩短关键连接。",
            (51, 68, 61, 76),
            (("C13", 58, 74, 180),),
            (Link("C13.1", "U2.31", 2.8, 3.2),),
        ),
        Task(
            "P2",
            "指示灯与电阻",
            "联合放置 D4 和 R9，缩短状态输出到指示灯、指示灯到限流电阻的两段连接。",
            (38, 66, 46, 75),
            (("D4", 40, 73, 0), ("R9", 44, 73, 180)),
            (Link("D4.2", "U2.16", 3.0, 3.8), Link("R9.2", "D4.1", 2.5, 3.0)),
        ),
        Task(
            "P3",
            "晶振负载电容",
            "将 C15 与 C16 分别靠近 Y1 的 1 脚与 3 脚，平衡两侧的焊盘距离。两条网络均须接通第三个焊盘。",
            (34, 56, 43, 66),
            (("C15", 35.5, 64.5, 0), ("C16", 35.5, 57.5, 0)),
            (Link("C15.1", "Y1.1", 2.3, 10.5), Link("C16.1", "Y1.3", 2.3, 5.8)),
            balance=0.25,
        ),
        Task(
            "P4",
            "USB 接口保护",
            "把 U3 放在 J5 附近，调整朝向，让两条连接器侧 USB 线都短，且实际试布长度接近。",
            (71, 47, 80.5, 58),
            (("U3", 73, 55, 0),),
            (Link("U3.3", "J5.3", 5.5, 6.5), Link("U3.1", "J5.2", 5.5, 6.5)),
            routed_balance=0.45,
        ),
    )
}


TASKS["P5"] = replace(
    TASKS["P4"],
    id="P5",
    title="USB 精细等长",
    prompt="调整 U3 的方向和位置，缩短 J5 侧两条走线。实际试布长度差必须不超过 0.05 mm。",
    routed_balance=0.05,
)


# Every pair has a pad-center limit. Multiple pairs on the same net share
# one budget for the complete tree. The first pair sets the probe pin order.
_SWITCH = (
    Link("C4.2", "U1.1", 2.6, 3.0),
    Link("C4.1", "U1.6", 2.6, 13.5),
    Link("L1.1", "U1.6", 7.0, 13.5),
    Link("D2.1", "L1.1", 4.0, 13.5),
)
_DIVIDERS = (
    Link("R1.2", "U1.4", 2.9, 6.25),
    Link("R2.1", "R1.2", 2.4, 6.25),
    Link("R3.2", "U1.3", 2.9, 5.5),
    Link("R4.1", "R3.2", 2.4, 5.5),
    Link("R5.1", "R4.2", 2.5, 2.75),
    Link("R1.1", "U1.5", 4.1, 11.0),
)
_FILTER = (
    Link("C1.1", "U1.5", 4.0, 11.0),
    Link("FB1.1", "C1.1", 3.3, 11.0),
    Link("FB1.2", "F1.1", 3.5, 3.8),
)
_POWER_START = (("C4", 64, 68.5, 0), ("L1", 63.25, 72.25, 0), ("D2", 62.5, 65.5, 180))
_RESISTORS = tuple(
    (f"R{i + 1}", 74.5, round(69.95 + 1.6 * i, 2), 180 if i % 2 else 0) for i in range(5)
)
JOINT = {
    t.id: t
    for t in (
        Task(
            "P6",
            "开关节点",
            "固定 U1，联合放置 C4、L1、D2。兼顾自举连接和开关节点的四个焊盘。",
            (59.5, 63, 69, 76),
            _POWER_START,
            _SWITCH,
        ),
        Task(
            "P7",
            "使能与反馈",
            "联合放置 R1 至 R5，接通使能、反馈、分压和输入网络，保留固定电源器件。",
            (71.5, 66.5, 79, 78.5),
            _RESISTORS,
            _DIVIDERS,
        ),
        Task(
            "P8",
            "降压电路",
            "联合放置开关节点的三个器件及五颗电阻。六条网络共享空间，所有分支均须连通。",
            (59.5, 63, 79, 78.5),
            _POWER_START + _RESISTORS,
            _SWITCH + _DIVIDERS,
        ),
        Task(
            "P9",
            "输入滤波与降压",
            "围绕固定 U1 联合放置十个器件。输入滤波、开关和反馈网络都须满足各自的距离及试布预算。",
            (59.5, 62.5, 79, 78.5),
            _POWER_START + _RESISTORS + (("C1", 70.25, 66.9, 180), ("FB1", 70.35, 63.65, 0)),
            _SWITCH + _DIVIDERS + _FILTER,
        ),
    )
}
TASKS.update(JOINT)

# Matched pairs share geometry, starting poses, probe order and acceptance limits.
TRADE = {}
for base, number in (("P8", 10), ("P9", 12)):
    task = JOINT[base]
    # Start with the input filter on the larger work order, even for fixed search.
    start = task.start if base == "P8" else task.start[-2:] + task.start[:-2]
    for offset, (profile, title, brief) in enumerate(
        (
            ("compact", "紧凑", "优先压缩元件包围盒面积并缩短走线，同时兼顾分区和走线拥挤程度。"),
            (
                "separate",
                "分区",
                "优先拉开开关组与反馈组的间距并减少走线拥挤，同时兼顾面积和线长。",
            ),
        )
    ):
        key = f"P{number + offset}"
        TRADE[key] = replace(
            task,
            id=key,
            title=f"{len(start)} 元件 · {title}",
            prompt=brief,
            profile=profile,
            start=start,
        )
TASKS.update(TRADE)


class Goal(BaseModel):
    """Search preferences on top of immutable task limits, never editable acceptance criteria."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    objective: Literal["shortest", "balanced", "minimax"]
    scope: Literal["global", "refine"]
    span_cap_mm: float | None = Field(default=None, gt=0, le=20)
    balance_mm: float | None = Field(default=None, ge=0, le=10)


class JointGoal(Goal):
    """Solver priorities are distinct from the evaluator's fixed routing order."""

    first: list[str] = Field(default_factory=list, max_length=10)

    def check(self, movable):
        if len(set(self.first)) != len(self.first) or not set(self.first).issubset(movable):
            raise ValueError("Prioritize distinct movable references only")


class TradeGoal(JointGoal):
    """Search coefficients, independent of the host's scoring weights."""

    compact: float = Field(default=0, ge=0, le=5)
    separate: float = Field(default=0, ge=0, le=5)
    spread: float = Field(default=0, ge=0, le=5)


def goal_model(key):
    if key in TRADE:
        return TradeGoal
    return JointGoal if key in JOINT else Goal
