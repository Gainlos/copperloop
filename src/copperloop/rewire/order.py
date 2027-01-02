"""Synthetic dispatch terms. Coordinates in 0.1 µm units, absolute, board top."""

from dataclasses import dataclass

from ..sheetdc import native
from ..transferlab.contract import need

UNIT = 10_000
LIMIT = 4
ROUTES = {"plus": (native.OLD_HIGH, native.HIGH, 4), "minus": (native.OLD_LOW, native.LOW, 1)}
PINS = {"plus": ("U2.4", "R1.1", "J2.2"), "minus": ("U2.5", "R1.2", "U2.3")}
WORKSPACE = (114.6, 82.9, 125.7, 88.6)


@dataclass(frozen=True)
class Work:
    high: bool
    low: bool
    reserve: int
    blocks: tuple


# Existing copper can remain underneath a fixture. New copper cannot be laid there.
E = (119.55, 84.25, 120.75, 85.41)
W = (117.83, 84.32, 118.79, 85.28)
ORDERS = {
    "P01": Work(False, False, 0, ()),
    "P02": Work(True, False, 0, (E,)),
    "P03": Work(False, True, 0, (W,)),
    "P04": Work(False, True, 1, (W,)),
    "P05": Work(True, True, 0, ((119.4, 84.55, 121.45, 85.53),)),
    "P06": Work(True, True, 1, ((119.4, 84.55, 121.45, 85.53),)),
}


def coords(p):
    return [round(n * UNIT) for n in p]


def route(item, side):
    normal, remote, _ = ROUTES[side]
    return remote if (item.high if side == "plus" else item.low) else normal


def start(base, item):
    from sexpdata import dumps, loads

    tree = loads(base[native.NAME].decode())
    for side, (normal, _, net) in ROUTES.items():
        path = route(item, side)
        if normal != path:
            native.alter(tree, normal, path, net)
    return {**base, native.NAME: dumps(tree).encode()}


def limits(item, load):
    need(load in (25, 250) and item.reserve in (0, 1), "operating_point")
    # Integer nA avoids rounding a marginal verdict.
    fixed = dict(
        tolerance=load * 10000,
        drift=load * 3000,
        quantization=312500,
        allowance=item.reserve * 625000,
        guard=50000,
    )
    return dict(load_ma=load, fixed_na=fixed, copper_na=5_000_000 - sum(fixed.values()))
