"""Held-out two-site fixture on the Vaillant interface board."""

from dataclasses import dataclass

from ...routing.board import PlatedTerminalCase
from .orders import Pair


@dataclass(frozen=True)
class ThermostatPair(Pair):
    @property
    def routes(self):
        return tuple(
            PlatedTerminalCase(c.level, c.objective, c.signal, c.width, c.window, terminal=terminal)
            if terminal
            else c
            for c, terminal in zip(super().routes, ("A1.5", None, None, "J1.3"), strict=True)
        )

    def public(self):
        return dict(
            super().public(),
            terminals=[getattr(c, "terminal", None) for c in self.routes],
            prompt=f"为两个测试夹具让位，移动 R1 和 R6，按自选顺序在正面重布四条网络。"
            f"保留通孔焊盘 A1.5 和 J1.3，每路总长不超过 {self.length:g} mm，"
            f"两路长度差不超过 {self.skew:g} mm，窗外铺铜变化不超过 {self.outside:g} mm²。"
            "保持元件朝向、过孔和其他对象不变。",
        )


THERMO = ThermostatPair(
    "E14",
    "thermo",
    (("R1", 108.24, 125.6, 270), ("R6", 142.4, 133.6, 0)),
    ("/PWM", "/OPTO_A", "/K7R", "/K7"),
    (104, 106, 168, 138),
    ((108.37, 126.48, 108.97, 127.08), (143.28, 133.73, 143.88, 134.33)),
    0.25,
    7.75,
    26.25,
    0.1,
)

UNSEEN = {THERMO.id: THERMO}
