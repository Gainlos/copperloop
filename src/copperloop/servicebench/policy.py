"""Local development orders. All values in ohms, millivolts, microamps and microseconds."""

from itertools import combinations, product

from ..transferlab.contract import need

PADS = ("R30", "R31", "R34", "R35", "R36", "R37")
FITTED = (15000, 1000, 137000, 10000, 10000, 2490)
STOCK = {
    590: "R1",
    1000: "R31",
    2490: "R2",
    10000: "R26",
    15000: "R4",
    36500: "R24",
    100000: "R3",
    137000: "R13",
}
LIMITS = ("shed", "recover", "ceiling", "short", "active", "feed", "bleed", "reference")


# Local acceptance limits. Use ±1% resistor endpoints, 1.2 µF on-board,
# alternate loads and reference voltage, independent comparator stress.
def order(*, extra=0, leak=50, deadline=5000, guard=15, feed=600, bleed=10000, shed=5000):
    return dict(
        extra_nf=extra,
        leak_ua=leak,
        recovery_us=deadline,
        guard_mv=guard,
        feed_ua=feed,
        bleed_ua=bleed,
        shed_us=shed,
    )


def options(budget):
    need(type(budget) is int and 0 <= budget <= 2, "parts budget")
    for size in range(budget + 1):
        for positions in combinations(range(6), size):
            for replacement in product(*[[r for r in STOCK if r != FITTED[i]] for i in positions]):
                design = list(FITTED)
                for i, ohm in zip(positions, replacement, strict=True):
                    design[i] = ohm
                yield tuple(design)


def changes(candidate):
    return {ref: new for ref, old, new in zip(PADS, FITTED, candidate, strict=True) if new != old}


def apply(parts, budget=2):
    need(type(budget) is int and 0 <= budget <= 2, "parts budget")
    need(
        type(parts) is dict
        and len(parts) <= budget
        and all(
            ref in PADS and type(val) is int and val in STOCK and val != FITTED[PADS.index(ref)]
            for ref, val in parts.items()
        ),
        "bill",
    )
    return tuple(parts.get(ref, v) for ref, v in zip(PADS, FITTED, strict=True))


# A development selection from the recorded calibration grid. Order is
# independent of disposition. Do not send identifiers to a participant.
AXES = (
    (0, 250, 500, 1000, 1500, 2000),
    (0, 50, 100, 150, 200, 250),
    (500, 2000, 5000),
    (5, 15, 30, 40),
    (200, 400, 600),
)
SELECTED = {
    "B01": (0, 50, 5000, 15, 600),
    "B02": (250, 50, 500, 5, 200),
    "B03": (250, 150, 500, 5, 400),
    "B04": (250, 0, 500, 40, 400),
    "B05": (500, 150, 5000, 15, 600),
    "B06": (0, 0, 500, 5, 400),
    "B07": (250, 50, 500, 15, 200),
    "B08": (250, 0, 2000, 15, 400),
    "B09": (0, 200, 5000, 15, 600),
    "B10": (250, 0, 2000, 40, 400),
    "B11": (500, 250, 5000, 15, 600),
    "B12": (1000, 0, 5000, 30, 600),
}


def conditions(point):
    extra, leak, deadline, guard, feed = point
    return order(extra=extra, leak=leak, deadline=deadline, guard=guard, feed=feed)
