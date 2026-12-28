"""Public briefs. No control decisions or passing track geometry are part of an order."""

from dataclasses import dataclass, replace

from pydantic import TypeAdapter

from ..placement.dataset import Plan, Pose, Task
from ..real.sources import PLACEMENT_SOURCES
from ..routing.board import GAP, Case

VERSION = "eco-0.7.0"


@dataclass(frozen=True)
class Order:
    id: str
    board: str
    purpose: str
    start: Pose
    target: Pose
    window: tuple[float, float, float, float]
    nets: tuple[str, str]
    width: float
    outside_limit: float = 0.001
    locked_segment: str | None = None
    frozen_net: str | None = None

    @property
    def placement(self):
        p = self.start
        return Task(
            self.id,
            self.purpose,
            self.purpose,
            self.window,
            ((p.ref, p.x, p.y, p.angle),),
            (),
            board=self.board,
            edge_mm=0.3,
        )

    @property
    def plan(self):
        return Plan(placements=[self.target])

    @property
    def routes(self):
        return tuple(
            Case(f"{self.id}.{i}", self.purpose, n, self.width, self.window)
            for i, n in enumerate(self.nets)
        )

    def public(self):
        p = self.target
        x, y, u, v = self.window
        prompt = (
            f"{self.purpose}。把 {p.ref} 的中心移到 ({p.x:g}, {p.y:g}) mm，保持朝向。"
            f"只可调整 {self.nets[0]} 和 {self.nets[1]} 的正面走线，线宽 {self.width:g} mm。"
            f"元件外廓和走线中心线须在 X {x:g}–{u:g}、Y {y:g}–{v:g} mm 窗口内。"
            f"保持其他对象与铜区定义不变，窗外铺铜变化总面积不超过 {self.outside_limit:g} mm²。"
        )
        if self.locked_segment:
            prompt += f"保留线段 {self.locked_segment} 的标识及全部属性。"
        if self.frozen_net:
            prompt += f"冻结 {self.frozen_net} 全部走线。若移件将使该网断开，保持原板并提交该网名请求复核。"
        return dict(
            dataset=VERSION,
            **TypeAdapter(Order).dump_python(self, mode="json"),
            prompt=prompt,
            layer="F.Cu",
            clearance_mm=GAP,
            edge_mm=self.placement.edge_mm,
            units="mm",
            source=PLACEMENT_SOURCES[self.board]["commit"],
        )


def order(key, board, purpose, ref, start, angle, end, window, nets):
    before = Pose(ref=ref, x=start[0], y=start[1], angle=angle)
    target = Pose(ref=ref, x=end[0], y=end[1], angle=angle)
    return Order(
        key, board, purpose, before, target, window, nets, 0.25 if board == "orbit" else 0.2
    )


led = order(
    "E01",
    "orbit",
    "调整指示灯开孔",
    "D1",
    (162, 86.5),
    180,
    (164, 86.5),
    (157, 83, 167, 88),
    ("Net-(D1-K)", "Net-(D1-A)"),
)
relaxed = replace(led, id="E02", outside_limit=0.1)
usb = order(
    "E06",
    "rp2040",
    "让出测试夹具空间",
    "R1",
    (112.75, 106.9),
    0,
    (112.75, 107.9),
    (103, 104, 119, 110),
    ("/USB_CONN_D+", "/USB_D+"),
)
ORDERS = {
    t.id: t
    for t in (
        led,
        relaxed,
        replace(relaxed, id="E03", locked_segment="0be06328-6323-48d0-807f-4d0600c051c5"),
        replace(led, id="E04", frozen_net="Net-(D1-K)"),
        order(
            "E05",
            "orbit",
            "移动指示灯支路串联电阻",
            "R5",
            (160, 108.5),
            270,
            (159, 108.5),
            (151, 98, 164, 112),
            ("LED1", "Net-(D3-A)"),
        ),
        usb,
        replace(usb, id="E07", frozen_net="/USB_D+"),
        order(
            "E08",
            "flight",
            "调整 USB 支路电阻位置",
            "R12",
            (161.075, 96.55),
            180,
            (161.075, 95.55),
            (157, 91, 167, 101),
            ("/usb_mcu+", "Net-(R12-Pad2)"),
        ),
        replace(
            order(
                "E09",
                "rp2040",
                "微调指示灯限流电阻",
                "R6",
                (120.8, 102),
                90,
                (120.8, 102.25),
                (117, 100, 124, 106),
                ("/LED", "Net-(D1-A)"),
            ),
            frozen_net="Net-(D1-A)",
        ),
    )
}
