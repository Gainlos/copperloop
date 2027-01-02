"""Closed-form lever and loaded reference ladders, with no circuit matrix.

R4 pin 1 (source), R7 pin 2 (drain), and R6 pin 1 (high) are the only
movable terminals. All loads and voltage margins are static fixture quantities.
"""

from itertools import product

import numpy as np

from ..leverlab import fixture

_CORNERS = np.array(list(product((-1, 1), repeat=9)), dtype=float)
_CORNERS.setflags(write=False)


def _validate(design, source, drain, high):
    if (
        type(design) not in (tuple, list)
        or len(design) != 3
        or any(
            type(v) is not int or v not in domain
            for v, domain in zip(design, fixture.DOMAINS, strict=True)
        )
    ):
        raise ValueError("resistor inventory")
    for name, value, allowed in (
        ("source", source, ("V5", "V12", "HIGH")),
        ("drain", drain, ("GND", "LOW")),
        ("high", high, ("V5", "V12")),
    ):
        if type(value) is not str or value not in allowed:
            raise ValueError("reference terminal " + name)


def _parallel(a, b):
    return a * b / (a + b)


def _ladder(r4, r5, r6, r7, rails, source, drain, high):
    top = rails[high]
    if source == "HIGH":
        if drain == "LOW":
            # R4 and R7 bridge the same two nodes in parallel.
            current = top / (r6 + _parallel(r4, r7) + r5)
            return current * r5, top - current * r6
        # The complete low divider loads the bottom arm of the high divider.
        load = _parallel(r7, r4 + r5)
        upper = top * load / (r6 + load)
        return upper * r5 / (r4 + r5), upper

    lower = rails[source] * r5 / (r4 + r5)
    if drain == "GND":
        return lower, top * r7 / (r6 + r7)
    # A series R6/R7 branch drives the Thevenin equivalent of R4/R5.
    z = _parallel(r4, r5)
    current = (top - lower) / (r6 + r7 + z)
    return lower + current * z, top - current * r6


def _measure(design, source, drain, high, points):
    _validate(design, source, drain, high)
    r1, r2, r3, r4, r5, r6, r7 = (np.asarray(fixture.values(design)) * (1 + points[:, :7] / 100)).T
    supply = 12 + 0.6 * points[:, 7]
    rails = {"V5": 5 + 0.25 * points[:, 8], "V12": supply}
    low, upper = _ladder(r4, r5, r6, r7, rails, source, drain, high)
    rails.update(HIGH=upper, LOW=low, GND=0)
    powers = [
        (rails[source] - low) ** 2 / r4,
        low**2 / r5,
        (rails[high] - upper) ** 2 / r6,
        (upper - rails[drain]) ** 2 / r7,
    ]
    unloaded = supply * (r2 + r3) / (r1 + r2 + r3)
    impedance = _parallel(r1, r2 + r3)
    sense = {}
    faults = []
    for key, load, bias in fixture.CONTACTS:
        current = 0.0 if load is None else (unloaded - bias) / (impedance + load)
        node = unloaded - impedance * current
        branch = node / (r2 + r3)
        sense[key] = branch * r3
        powers.extend(((supply - node) ** 2 / r1, branch**2 * r2, branch**2 * r3))
        if key in ("short", "bridge", "injected"):
            faults.append(np.abs(current))

    gaps = (
        np.minimum(sense["pressed_min"], sense["pressed_max"]) - low,
        upper - np.maximum(sense["pressed_min"], sense["pressed_max"]),
        np.minimum(sense["released_min"], sense["released_max"]) - upper,
        sense["open"] - upper,
        low - sense["short"],
        low - sense["bridge"],
        sense["injected"] - upper,
    )
    max_input = np.maximum.reduce([low, upper, *sense.values()])
    return [round(float(v.min()) * 1000 - 15, 6) for v in gaps] + [
        round(5000 - float(np.max(faults)) * 1e6, 6),
        round(float((supply - max_input - 2).min()) * 1000, 6),
        round(100 - float(np.max(powers)) * 1000, 6),
    ]


def evaluate(design, source, drain, high):
    """Worst margins in fixture.LABELS order over 512 settings × eight contacts."""
    return _measure(design, source, drain, high, _CORNERS)


def sample(design, source, drain, high, signs):
    """One setting for R1..R7, V12, V5 with -1/0/+1 low/nominal/high levels."""
    if (
        type(signs) not in (tuple, list)
        or len(signs) != 9
        or any(type(x) is not int or x not in (-1, 0, 1) for x in signs)
    ):
        raise ValueError("nine integer tolerance settings required")
    return _measure(design, source, drain, high, np.asarray([signs], dtype=float))
