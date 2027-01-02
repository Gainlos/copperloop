"""Frozen synthetic vendor data. Lengths are integer micrometres and costs are cents."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ..indicator import electrical
from ..indicator.spec import ORDERS

BASES = json.loads(Path(__file__).with_name("boards.json").read_bytes())
KEY = "K01"
PROTOCOL = "copperloop-assembly-change-1"
LOT = 200
BUDGET = 3000
HEIGHT = {"L01": 1100, "L02": 900, "L03": 1350}
ANGULAR = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}
PLACEMENT = 100
COVERAGE = 85
LAND_CORE = 900


@dataclass(frozen=True)
class Part:
    cents: int
    stock: int
    height: int
    cathode_side: int
    rating_ua: int
    bin_id: str = "RED"
    spacing: int = 1800
    contact_length: int = 520
    contact_width: int = 600

    def public(self):
        data = asdict(self)
        data["saturation_a"] = electrical.LEDS[data.pop("bin_id")]["is_a"]
        return data


# The bin selects only the electrical model. All packages emit red in this exercise.
CATALOG = {
    "ORIG": Part(5, 0, 800, 1, 2400),
    "BX1": Part(4, 200, 780, -1, 2200),
    "BX2": Part(5, 400, 1200, 1, 2300),
    "BX3": Part(6, 400, 850, 1, 2100, "AMBER"),
    "BX4": Part(3, 800, 800, 1, 1800),
    "BX5": Part(2, 800, 820, 1, 2300, spacing=1460),
    "BX6": Part(7, 600, 830, -1, 2300),
    "BX7": Part(5, 100, 780, 1, 2200),
}


def public():
    boards = {}
    for k, order in ORDERS.items():
        c = electrical.constraints(order)
        for obsolete in ("leds", "resistor_ohms", "resistor_cents", "resistor_stock"):
            del c[obsolete]
        boards[k] = dict(
            rail=order.rail,
            rail_v=order.volts,
            height_limit=HEIGHT[k],
            quantity=LOT,
            branch=c,
            board_sha256=BASES[k]["saved_sha256"],
        )
    return dict(
        task=KEY,
        protocol=PROTOCOL,
        boards=boards,
        catalogue={k: v.public() for k, v in CATALOG.items()},
        placement_error=PLACEMENT,
        land_core_side=LAND_CORE,
        min_coverage_percent=COVERAGE,
        budget_cents=BUDGET,
        angles=list(ANGULAR),
    )
