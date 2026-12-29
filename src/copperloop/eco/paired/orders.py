"""One joint placement and routing brief, instantiated on three pinned layouts."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from ...placement.dataset import Plan, Pose, Rect, Task
from ...real.sources import PLACEMENT_SOURCES
from ...routing.board import GAP, Case

PROTOCOL = "eco-pair-0.7.5"
GRID = 0.25
LIMIT = 4
Step = Annotated[int, Field(strict=True, ge=-8, le=8)]


class Sites(BaseModel):
    model_config = ConfigDict(extra="forbid")
    a: list[Step] = Field(min_length=2, max_length=2)
    b: list[Step] = Field(min_length=2, max_length=2)


class Proposal(Sites):
    order: list[Annotated[int, Field(strict=True)]] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def permutation(self):
        if sorted(self.order) != [1, 2, 3, 4]:
            raise ValueError("Order must contain net indices 1, 2, 3 and 4 exactly once")
        return self


@dataclass(frozen=True)
class Launch:
    signal: str
    pin: str
    anchor: tuple[float, float]
    locked: tuple[str, ...]


@dataclass(frozen=True)
class Pair:
    id: str
    board: str
    start: tuple[tuple[str, float, float, int], ...]
    nets: tuple[str, ...]
    window: Rect
    slots: tuple[Rect, ...]
    width: float
    skew: float
    length: float
    outside: float
    launches: tuple[Launch, ...] = ()

    @property
    def placement(self):
        return Task(
            self.id, "Joint ECO", "", self.window, self.start, (), board=self.board, edge_mm=0.3
        )

    @property
    def routes(self):
        return tuple(
            Case(f"{self.id}.{i}", "Joint ECO", n, self.width, self.window)
            for i, n in enumerate(self.nets, 1)
        )

    def plan(self, p):
        return Plan(
            placements=[
                Pose(ref=ref, x=round(x + dx * GRID, 6), y=round(y + dy * GRID, 6), angle=angle)
                for (ref, x, y, angle), (dx, dy) in zip(self.start, [p.a, p.b], strict=True)
            ]
        )

    def public(self):
        a, b = self.placement.refs
        return dict(
            **TypeAdapter(Pair).dump_python(self, mode="json"),
            protocol=PROTOCOL,
            gap_mm=GAP,
            grid_mm=GRID,
            limit=LIMIT,
            source=PLACEMENT_SOURCES[self.board]["commit"],
            prompt=f"为新测试夹具腾出禁入区。联合移动 {a} 和 {b}，按自选顺序在正面重布四条网络。"
            f"两路总线长之差 ≤ {self.skew:g} mm，每路 ≤ {self.length:g} mm，窗外铺铜变化 ≤ {self.outside:g} mm²。"
            "保持元件朝向、过孔、锁定走线和其他对象不变。",
        )


PAIRS = {
    p.id: p
    for p in (
        Pair(
            "E10",
            "rp2040",
            (("R1", 112.75, 106.9, 0), ("R2", 112.75, 105.7, 0)),
            ("/USB_CONN_D+", "/USB_D+", "/USB_CONN_D-", "/USB_D-"),
            (103, 103, 119, 110),
            ((111.9, 105.95, 113.15, 106.65), (110.55, 105.60, 110.95, 106.30)),
            0.2,
            1.0,
            14.5,
            0.1,
            (
                Launch(
                    "/USB_CONN_D-",
                    "J1.2",
                    (109.1, 105.95),
                    (
                        "f354f75c-afc0-4198-9a37-35cdc41a8d12",
                        "fe04cf10-b5e6-45ef-9ee3-1b72f28b98b6",
                        "077fc28b-208b-4006-85ac-cb41613c136d",
                        "aebe8b81-b471-404e-941b-ddad02c2a314",
                    ),
                ),
                Launch(
                    "/USB_D-",
                    "U2.46",
                    (113.95, 106.1),
                    (
                        "2af972e1-7abd-40f2-afc9-399c348321b2",
                        "9e363872-22af-49f2-82a8-8701c060e477",
                    ),
                ),
            ),
        ),
        Pair(
            "E11",
            "flight",
            (("R12", 161.075, 96.55, 180), ("R13", 161.025, 98.375, 180)),
            ("/usb_mcu+", "Net-(R12-Pad2)", "/usb_mcu-", "/usb_esd-"),
            (157, 91, 167, 101),
            ((160.6, 98.9, 161.5, 99.15),),
            0.2,
            1.65,
            9.5,
            0.1,
        ),
        Pair(
            "E12",
            "orbit",
            (("R5", 160, 108.5, 270), ("R4", 165.25, 108.5, 270)),
            ("LED1", "Net-(D3-A)", "LED2", "Net-(D2-A)"),
            (151, 97, 168, 112),
            ((159.6, 109.45, 160.4, 109.95), (164.85, 109.45, 165.65, 109.95)),
            0.25,
            4,
            19,
            0.1,
            (
                Launch(
                    "LED2",
                    "U16.15",
                    (160.45, 104.813604),
                    (
                        "9f892cb3-37dd-40c0-b65b-aa3a5ff58a7a",
                        "f9e71a97-e0bb-498a-9774-134bc9c252a9",
                    ),
                ),
            ),
        ),
    )
}
