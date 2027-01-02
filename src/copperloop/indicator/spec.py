"""Public protected-project assignments. All distances in millimetres."""

from dataclasses import dataclass

from ..receivers.spec import BOARDS

PROTOCOL = "copperloop-indicator-1"
R = "R910"
D = "D910"
SIGNAL = "CL_IND"
DIRECTIONS = {"E": (1, 0), "S": (0, 1), "W": (-1, 0), "N": (0, -1)}
WIDTH = 0.3


@dataclass(frozen=True)
class WorkOrder:
    key: str
    source: str
    rail: str
    volts: float
    schematic_xy: tuple[float, float]

    @property
    def project(self):
        return BOARDS[self.source]


ORDERS = {
    r.key: r
    for r in (
        WorkOrder("L01", "N04", "VCC", 5, (50.8, 185.42)),
        WorkOrder("L02", "N03", "+3.3V", 3.3, (50.8, 274.32)),
        WorkOrder("L03", "N05", "+5V", 5, (50.8, 274.32)),
    )
}


def ends(location):
    x, y, heading = location
    dx, dy = DIRECTIONS[heading]
    return [(round(x + i * dx, 6), round(y + i * dy, 6)) for i in (-1, 1)]
