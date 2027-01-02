"""Settled comparator fixture. SI physical inputs and readouts, finite endpoints.

The enumerator solves a two-node conductance matrix. The scalar audit solves a
different circuit reduction using exact rational arithmetic on decimal inputs.
Neither model extrapolates to transient performance or manufacturer guarantees.
"""

from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
from itertools import product
from math import isfinite

import numpy as np

PUSH = "TLV7031DBVR"
DRAIN = "TLV7041DBVR"
PARTS = (PUSH, DRAIN)
DIVIDERS = (82, 91, 100, 110, 120)
FEEDBACK = (220, 270, 300, 330, 360, 390, 430, 470)
PULLUPS = (0, 2.2, 3.3, 4.7, 6.8, 8.2, 10, 12, 15, 18, 22, 33, 47, 68, 100)
LOADS = (47, 68, 100, 150, 220)
_FIELDS = ("v", "rt", "rb", "rf", "ru", "rl", "rd", "off", "ib", "offset", "hyst")
_TARGET = (1, 1, 0, 0, 1)
_SIGNALS = (0, 2, 5, 8, 5, 2)
_GUARD = 1e-11


def _number(x):
    try:
        return type(x) in (int, float) and isfinite(x)
    except OverflowError:
        return False


def _valid_design(design, load_k, current_limit_ma):
    if type(design) is not list or len(design) != 5:
        raise ValueError("design")
    part, rt, rb, rf, ru = design
    if type(part) is not str or part not in PARTS:
        raise ValueError("part")
    if any(
        type(x) is not int or x not in allowed
        for x, allowed in ((rt, DIVIDERS), (rb, DIVIDERS), (rf, FEEDBACK))
    ):
        raise ValueError("resistors")
    if not _number(ru) or ru not in PULLUPS:
        raise ValueError("pullup")
    if type(load_k) is not int or load_k not in LOADS:
        raise ValueError("load")
    if not _number(current_limit_ma) or current_limit_ma <= 0:
        raise ValueError("current_limit")


def _physical(case):
    if type(case) is not dict or case.keys() != {"part", *_FIELDS}:
        raise ValueError("corner")
    if type(case["part"]) is not str or case["part"] not in PARTS:
        raise ValueError("part")
    if not all(_number(case[k]) for k in _FIELDS):
        raise ValueError("physical_value")
    if any(case[k] <= 0 for k in ("v", "rt", "rb", "rf", "rl", "rd")):
        raise ValueError("physical_value")
    if any(case[k] < 0 for k in ("ru", "off", "hyst")) or (
        case["part"] == PUSH and case["off"] != 0
    ):
        raise ValueError("physical_value")


def _walk(v, rise, fall):
    # High denotes drive-high or release. Output logic levels are checked
    # independently. Equality retains the previous command. An immediate
    # reversal at the same Vin is an unstable stimulus, not a settled read.
    previous = 1
    steps = []
    for n in _SIGNALS:
        vin = v * n / 10
        if previous and vin > rise:
            previous = 0
        elif not previous and vin < fall:
            previous = 1
        if (previous and vin > rise) or (not previous and vin < fall):
            raise ValueError("unstable")
        steps.append(previous)
    return steps[1:]


def _exact(case):
    v, rt, rb, rf, ru, rl, rd, off, ib, offset, hyst = (Fraction(str(case[k])) for k in _FIELDS)
    source = rt * rb / (rt + rb)
    ref = (v / rt - ib) * source
    feed = 1 / (source + rf)
    pull = 1 / ru if ru else 0

    def operating(high):
        release = high and case["part"] == DRAIN
        drive = 0 if release else 1 / rd
        current = ref * feed + v * pull + (v * drive if high else 0) - (off if release else 0)
        out = current / (feed + pull + drive + 1 / rl)
        return out, (ref * rf + out * source) / (rf + source)

    high, rh = operating(True)
    low, rlow = operating(False)
    rise = rh + offset + hyst / 2
    fall = rlow + offset - hyst / 2
    return dict(
        high_v=high,
        low_v=low,
        ref_high_v=rh,
        ref_low_v=rlow,
        sink_a=low / rd,
        rise_v=rise,
        fall_v=fall,
        steps=_walk(v, rise, fall),
    )


def _to_floats(row):
    result = {}
    try:
        for key, value in row.items():
            if key == "steps":
                result[key] = list(value)
            else:
                result[key] = float(value)
                if not isfinite(result[key]):
                    raise ArithmeticError("nonfinite_scalar")
    except OverflowError as exc:
        raise ArithmeticError("nonfinite_scalar") from exc
    return result


def scalar(case: dict) -> dict:
    """Recompute the case from its physical numbers, including the Vin history."""
    _physical(case)
    return _to_floats(_exact(case))


@lru_cache(maxsize=4)
def _geometry(drain, pull):
    # Integer percent factors avoid spurious 8117.999... ohm endpoints.
    arms = (
        (3.135, 3.465),
        (990, 1010),
        (990, 1010),
        (990, 1010),
        (990, 1010) if pull else (0,),
        (950, 1050),
        (50.0, 200.0),
        (0.0, 2e-7) if drain else (0.0,),
        (-2e-9, 2e-9),
        (-0.008, 0.008),
        (0.002, 0.017),
    )
    out = np.array(list(product(*arms)), dtype=float, order="C").T.copy()
    out.setflags(write=False)
    return out


def _physical_grid(design, load_k):
    part, rt, rb, rf, ru = design
    grid = _geometry(part == DRAIN, ru != 0).copy()
    grid[1:6] *= np.array([rt, rb, rf, ru, load_k])[:, None]
    # All allowed component endpoints are integral numbers of ohms.
    np.rint(grid[1:6], out=grid[1:6])
    return grid


def _nodal(grid, part, pull):
    v, rt, rb, rf, ru, rl, rd, off, ib, offset, hyst = grid
    gu = 1 / ru if pull else 0
    gf = 1 / rf
    gref = 1 / rt + 1 / rb + gf
    ref_in = v / rt - ib

    def solve(driver, output_in):
        gout = gf + gu + driver + 1 / rl
        det = gref * gout - gf * gf
        out = (gref * output_in + gf * ref_in) / det
        ref = (gout * ref_in + gf * output_in) / det
        return out, ref

    drive = 1 / rd if part == PUSH else 0
    high, rh = solve(drive, v * (gu + drive) - off)
    low, rlow = solve(1 / rd, v * gu)
    rise = rh + offset + hyst * 0.5
    fall = rlow + offset - hyst * 0.5
    # Subtract only the same physical sample. The shared offset cancels.
    return dict(
        high=high / v,
        low=low / v,
        ref_high=rh / v,
        ref_low=rlow / v,
        rise=rise / v,
        fall=fall / v,
        window=(rh - rlow + hyst) / v,
        sink_ma=1000 * low / rd,
    )


def _metrics(case, result):
    v = Fraction(str(case["v"]))
    values = {
        key: result[key + "_v"] / v
        for key in ("high", "low", "ref_high", "ref_low", "rise", "fall")
    }
    values.update(window=values["rise"] - values["fall"], sink_ma=result["sink_a"] * 1000)
    return values


def _history(values, exact):
    rise = values["rise"]
    fall = values["fall"]
    high = np.ones(len(rise), dtype=bool)
    uncertain = rise <= fall + _GUARD
    ok = np.ones(len(rise), dtype=bool)
    for j, n in enumerate(_SIGNALS):
        vin = n / 10
        uncertain |= (np.abs(rise - vin) <= _GUARD) | (np.abs(fall - vin) <= _GUARD)
        high = np.where(high, vin <= rise, vin < fall)
        if j:
            ok &= high == _TARGET[j - 1]
    for i in np.flatnonzero(uncertain):
        ok[i] = tuple(exact(int(i))[0]["steps"]) == _TARGET
    return ok


def _assess(design, load_k, current_limit_ma, *, detail):
    _valid_design(design, load_k, current_limit_ma)
    grid = _physical_grid(design, load_k)
    part = design[0]
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        values = _nodal(grid, part, design[-1] != 0)
    if not all(np.isfinite(row).all() for row in values.values()):
        raise ArithmeticError("nonfinite_grid")

    def corner(i):
        return dict(part=part, **dict(zip(_FIELDS, grid[:, i].tolist(), strict=True)))

    cache = {}

    def exact(i):
        if i not in cache:
            row = corner(i)
            y = _exact(row)
            cache[i] = (y, _metrics(row, y))
        return cache[i]

    # Use the vector result only when clearly separated from the gate. At
    # a near-equality, replay every possibly active corner, not just argmax.
    thresholds = {
        "high": (0.70, None),
        "low": (None, 0.30),
        "ref_high": (0, 1),
        "ref_low": (0, 1),
        "rise": (0.54, 0.59),
        "fall": (0.41, 0.46),
        "window": (0.10, 0.15),
        "sink_ma": (None, current_limit_ma),
    }
    witnesses = {}
    bounds = {}
    checks = {}

    def save(label, i):
        if detail:
            witnesses[label] = dict(corner=corner(i), prediction=_to_floats(exact(i)[0]))

    for name, x in values.items():
        passed = True
        bounds[name] = []
        for side, (label, limit) in enumerate(zip(("min", "max"), thresholds[name], strict=True)):
            idx = int(x.argmax() if side else x.argmin())
            edge = float(x[idx])
            if limit is not None:
                if abs(edge - limit) <= _GUARD:
                    active = np.flatnonzero(np.abs(x - edge) <= 2 * _GUARD)
                    choose = max if side else min
                    idx = choose(map(int, active), key=lambda n: exact(n)[1][name])
                    value = exact(idx)[1][name]
                    cut = Fraction(str(limit))
                    passed &= value <= cut if side else value >= cut
                else:
                    passed &= edge <= limit if side else edge >= limit
            save(f"{name}_{label}", idx)
            bounds[name].append(float(exact(idx)[1][name]) if detail or idx in cache else edge)
        checks[name] = passed
    common_high = checks.pop("ref_high")
    common_low = checks.pop("ref_low")
    checks["common_mode"] = common_high and common_low
    checks["sink"] = checks.pop("sink_ma")
    history = _history(values, exact)
    checks["steps"] = bool(history.all())
    save("steps", int(history.argmin()))
    return dict(
        status="pass" if all(checks.values()) else "failed",
        count=grid.shape[1],
        checks=checks,
        bounds=bounds,
        witnesses=witnesses,
    )


def assess(design: list, load_k: int = 100, current_limit_ma: float = 0.5) -> dict:
    """Min/max ratios except sink_ma in mA. Witness readouts remain in SI."""
    return _assess(design, load_k, current_limit_ma, detail=True)
