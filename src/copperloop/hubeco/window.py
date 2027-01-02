"""An explicit, narrow resistor-network model of the unpowered accessory port."""

from itertools import product
from math import log

from ..transferlab.contract import need

OHMS = (15000, 1000, 10000, 10000, 137000, 10000, 10000, 2490)


def corner(r, sys, ref1, ref2, leakage):
    pull, bleed, top, bottom, la, lb, ha, hb = r
    conductance = 1 / pull + 1 / bleed + 1 / (top + bottom)
    ratio = bottom / (top + bottom)
    source = sys / pull - leakage
    v = source / conductance
    sense = v * ratio
    short = source / (conductance + 1) * ratio
    low = ref1 * lb / (la + lb)
    high = ref2 * hb / (ha + hb)
    # Deliberate ±15 mV stress allowance, not a device guarantee.
    margin = min(sense - low, high - sense, low - short, 4.75 * ratio - high) - 0.015
    return dict(
        off_mv=1000 * v,
        low_mv=1000 * low,
        high_mv=1000 * high,
        clear_mv=1000 * sense,
        short_mv=1000 * short,
        margin_mv=1000 * margin,
        decay_us=1.2 * log((5.25 - v) / (0.50 - v)) / conductance if v < 0.50 else None,
    )


def envelope():
    rows = [
        corner([a * b for a, b in zip(OHMS, scale, strict=True)], voltage, r1, r2, leak)
        for scale in product((0.99, 1.01), repeat=8)
        for voltage, r1, r2, leak in product(
            (4.75, 5.25), (1.223, 1.260), (1.223, 1.260), (0, 50e-6)
        )
    ]
    need(
        all(x["margin_mv"] > 0 and x["off_mv"] < 500 and x["decay_us"] is not None for x in rows),
        "bias margins",
    )
    return dict(
        corners=len(rows),
        limits={k: [round(f(row[k] for row in rows), 5) for f in (min, max)] for k in rows[0]},
    )
