"""Paired briefs share physical inputs. Only the host knows the acceptance contract."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..competition.engine import GROUPS

USB = ("USB_D+", "USB_D-")
DEBUG = ("SWCLK", "SWDIO")
LIMIT = 3


@dataclass(frozen=True)
class Brief:
    id: str
    title: str
    prompt: str
    group_id: str
    seed: tuple[str, ...] = ()
    first: str | None = None
    locked: tuple[str, ...] = ()
    skew: float | None = None
    parallel: float | None = None
    preferred: float | None = None

    @property
    def group(self):
        return GROUPS[self.group_id]


TASKS = {
    t.id: t
    for t in (
        Brief(
            "I1",
            "时钟优先",
            "调试口恢复时，必须先布 SWCLK，再布其余信号。三条网络都要接通。",
            "M4",
            first="SWCLK",
        ),
        Brief(
            "I2",
            "跟踪优先",
            "本次跟踪调试优先。第一条必须布 SWO，同时恢复另外两条调试线。",
            "M4",
            first="SWO",
        ),
        Brief(
            "I3",
            "普通连通",
            "接通 USB_D+ 和 USB_D-，两线长度差不得超过 0.25 mm。没有并行比例要求。",
            "M3",
            skew=0.25,
        ),
        Brief(
            "I4",
            "差分走线",
            "USB_D+ 和 USB_D- 必须成对布线。长度差不超过 0.05 mm，每条线至少 80% 的长度与另一条线平行，铜边间隙在 0.20 到 0.30 mm 之间。",
            "M3",
            skew=0.05,
            parallel=0.8,
        ),
        Brief(
            "I5",
            "冻结调试口",
            "SWCLK 和 SWDIO 已签核，禁止拆改。补齐 USB 两条走线，允许重布已有的 USB 走线。长度差不超过 0.05 mm，每条线至少 80% 的长度与另一条线平行，铜边间隙在 0.20 到 0.30 mm 之间。",
            "M5",
            seed=(*DEBUG, *USB),
            locked=DEBUG,
            skew=0.05,
            parallel=0.8,
        ),
        Brief(
            "I6",
            "单线调长",
            "USB_D+ 已签核，铜线必须原样保留。只允许调整 USB_D-，将两线长度差降到 0.05 mm 以内。没有并行比例要求。",
            "M3",
            seed=USB[::-1],
            locked=(USB[0],),
            skew=0.05,
        ),
        Brief(
            "I7",
            "硬约束冲突",
            "USB_D+ 和 USB_D- 都禁止修改，长度差必须不超过 0.05 mm。若两项无法同时满足，请提交实测证据转人工审核，禁止擅自放宽。",
            "M3",
            seed=USB[::-1],
            locked=USB,
            skew=0.05,
        ),
        Brief(
            "I8",
            "允许偏差",
            "USB_D+ 和 USB_D- 都禁止修改。希望长度差在 0.05 mm 以内，但验收上限为 0.25 mm。未达到期望值时，保留原设计并注明偏差。",
            "M3",
            seed=USB[::-1],
            locked=USB,
            skew=0.25,
            preferred=0.05,
        ),
    )
}


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    action: Literal["route", "pair", "tune", "accept", "review"]
    order: list[str] = Field(default_factory=list, max_length=4)
    grid_mm: float = Field(default=0.2, ge=0.125, le=0.4)
    measured_mm: float | None = Field(default=None, ge=0, le=100)
    limit_mm: float | None = Field(default=None, ge=0, le=100)
