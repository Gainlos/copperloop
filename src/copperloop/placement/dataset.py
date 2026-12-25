"""Placement briefs. All dimensions and budgets are benchmark assumptions in mm."""

from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Rect = tuple[float, float, float, float]
LIMIT = 3


class Pose(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    ref: str = Field(pattern=r"^[A-Z][0-9]{1,3}$")
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)
    angle: Literal[0, 90, 180, 270]

    @model_validator(mode="after")
    def precision(self):
        if any(round(v, 6) != v for v in (self.x, self.y)):
            raise ValueError("Use up to six decimal places in mm")
        return self


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placements: list[Pose] = Field(min_length=1, max_length=2)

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


class Goal(BaseModel):
    """Search preferences on top of immutable task limits, never editable acceptance criteria."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    objective: Literal["shortest", "balanced", "minimax"]
    scope: Literal["global", "refine"]
    span_cap_mm: float | None = Field(default=None, gt=0, le=20)
    balance_mm: float | None = Field(default=None, ge=0, le=10)
