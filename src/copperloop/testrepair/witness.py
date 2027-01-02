"""Second implementation of local, one-point circuit measurements."""

import math
from functools import lru_cache

from ..transferlab.contract import need
from . import cases


def scale(resistors, point):
    return [v * (100 + d) / 100 for v, d in zip(resistors, point, strict=True)]


def lever(parts, x):
    f, t, b, lo, a, hi, c = scale(cases.lever.values(parts), x[:7])
    vs = 12 + 0.6 * x[7]
    vl = 5 + 0.25 * x[8]
    low = vl / (1 + lo / a)
    high = vl / (1 + hi / c)
    level = []
    fault = []
    powers = [(vl - low) ** 2 / lo, low**2 / a, (vl - high) ** 2 / hi, high**2 / c]
    for i, load in enumerate((950, 1050, 4465, 4935, None, 0, 10, 100)):
        y = 1 / load if load else 0
        ext = 12 if i == 7 else 0
        node = (vs / f + ext * y) / (1 / f + 1 / (t + b) + y) if load != 0 else 0
        if i >= 4:
            fault.append(abs((node - ext) * y if load != 0 else vs / f))
        measured = node / (1 + t / b)
        powers.extend(((node - vs) ** 2 / f, (node - measured) ** 2 / t, measured**2 / b))
        level.append(measured)
    deltas = [
        min(level[:2]) - low,
        high - max(level[:2]),
        min(level[2:4]) - high,
        level[4] - high,
        low - level[5],
        low - level[6],
        level[7] - high,
    ]
    return [v * 1000 - 15 for v in deltas] + [
        5000 - max(fault) * 1e6,
        (vs - 2 - max(*level, low, high)) * 1000,
        100 - 1000 * max(powers),
    ]


def hub(settings, selection, x):
    f, d, t, b, lt, lb, ht, hb = scale((*selection[:2], 10000, 10000, *selection[2:]), x[:8])
    ref = (1223, 1241.5, 1260)[x[8] + 1]
    lower = ref / (1 + lt / lb)
    upper = ref / (1 + ht / hb)
    load = d * (t + b) / (d + t + b)
    impedance = f * load / (f + load)
    tau = impedance * (1200 + settings["extra_nf"]) / 1000
    fraction = load / (f + load)
    off = 5250 * fraction
    held = off / (impedance + 1)
    ratio = b / (t + b)
    remaining = off + (5250 - off) * math.exp(-settings["shed_us"] / tau)
    final = max(0, 4750 * fraction - impedance * settings["leak_ua"] / 1000)
    voltage = final * (1 - math.exp(-settings["recovery_us"] / tau))
    g = settings["guard_mv"]
    return [
        500 - remaining,
        ratio * voltage - lower - g,
        upper - ratio * off - g,
        lower - ratio * held - g,
        ratio * 4750 - upper - g,
        settings["feed_ua"] - 5250000 / f,
        settings["bleed_ua"] - 5250000 / d,
        105 - 1000 * max(lower / lb, upper / hb),
    ]


@lru_cache(maxsize=30000)
def challenge(key, levels, point):
    family = "lever" if key == "L" else "hub"
    selection = cases.parts(family, levels)
    if family == "lever":
        return lever(selection, point)
    return hub(cases.hub.conditions(cases.hub.SELECTED[key]), selection, point)


def verify(case, event):
    levels, point, values = event
    family, name, _ = case
    need(
        len(levels) == len(cases.DOMAINS[family])
        and all(type(i) is int and 0 <= i <= 7 for i in levels),
        "level",
    )
    need(len(point) == 9 and all(type(x) is int and x in (-1, 0, 1) for x in point), "point")
    design = cases.parts(family, levels)
    if family == "hub":
        cases.hub.apply(cases.hub.changes(design))
    expected = challenge(
        name.split(".")[0] if family == "hub" else "L", tuple(levels), tuple(point)
    )
    need(
        len(values) == len(expected)
        and all(
            type(a) in (int, float) and abs(a - b) < 5.01e-7 and (a < 0) == (round(b, 6) < 0)
            for a, b in zip(values, expected, strict=True)
        ),
        "meter",
    )
