"""Exact piecewise response on a discrete, ideal two-capacitor ADC fixture.

All times are in us, resistances in kOhm, capacitances in pF, voltages as
fractions of supply. This returns observations only, with no acceptance gate.
"""

from __future__ import annotations

import math

import numpy as np

from copperloop.multiplex import limits, nodal

_RANGES = {
    "hold_pf": (1, 100),
    "ron_k": (1, 10),
    "wait_us": (1, 150),
    "window_us": (1, 100),
    "gap_us": (1, 50),
    "reads": (1, 2),
}


def _schedule(value):
    if type(value) is not dict or value.keys() != _RANGES.keys():
        raise ValueError("schedule")
    for key, (low, high) in _RANGES.items():
        if type(value[key]) is not int or not low <= value[key] <= high:
            raise ValueError("schedule")
    return dict(value)


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _thresholds(values):
    if (
        type(values) is not list
        or len(values) != 3
        or not all(map(_finite, values))
        or not 0 < values[0] < values[1] < values[2] < 1
    ):
        raise ValueError("cuts")
    return np.array(values, dtype=float)


def _transition(a, b, c, time):
    # dx/dt = [[-a-b,b],[c,-c]] x for x = (P - target, H - target).
    # The slow rate is det / fast, avoiding subtraction of similar eigenvalues.
    delta = np.hypot(a + b - c, 2 * np.sqrt(b * c))
    fast = (a + b + c + delta) * 0.5
    slow = a * c / fast
    e = np.exp(-time * slow)
    f = np.exp(-time * fast)
    d = e * (-np.expm1(-time * delta)) / delta
    u = (c - slow) / delta
    v = (a + b - slow) / delta
    return u * e + v * f, b * d, c * d, v * e + u * f


def _sample(batch, timing):
    # Four C1/pad combinations per KCL solve. The two supplies give identical
    # normalized responses, so the last bit of each ID can be expanded at output.
    cp = (
        batch.cap * np.asarray(limits.CAP_SCALE)[:, None]
        + np.asarray(batch.case.adc_pf)[None, :]
        + batch.extra
    )
    cp = cp.reshape(1, 4, 1, 1, 1)
    z = batch.z.reshape(-1, 1, 1, 1, 1)
    a = 1000 / (z * cp)
    b = 1000 / (timing["ron_k"] * cp)
    c = 1000 / (timing["ron_k"] * timing["hold_pf"])
    pp, ph, hp, hh = _transition(a, b, c, timing["window_us"])
    # Axes: resistance corner, (C1,ADC), before, after, unrelated H precharge.
    dc = batch.dc[:, 2, :]
    old = dc[:, None, :, None, None]
    new = dc[:, None, None, :, None]
    dp = (old - new) * np.exp(-a * timing["wait_us"])
    dh = np.asarray([0.0, 1.0]) - new
    samples = []
    for step in range(timing["reads"]):
        if step:
            dp = dp * np.exp(-a * timing["gap_us"])
        dp, dh = pp * dp + ph * dh, hp * dp + hh * dh
        p, h = new + dp, new + dh
        if not np.isfinite(p).all() or not np.isfinite(h).all():
            raise ArithmeticError("nonfinite_sample")
        samples.append((p, h))
    return samples, new


def assess(profile: str, design: list, extra_pf: int, cuts: list, schedule: dict) -> dict:
    """Report exact extrema of this finite test, including unchanged inputs."""
    if type(profile) is not str or type(design) is not list or type(extra_pf) is not int:
        raise ValueError("fixture")
    case = limits.validate(profile, design, extra_pf)
    thresholds = _thresholds(cuts)
    timing = _schedule(schedule)
    batch = nodal._Batch(case, design, extra_pf)
    with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
        samples, target = _sample(batch, timing)
    last = samples[-1][1]
    errors = np.abs(last - target)
    # Open outer bands. A negative distance means H crossed a decision boundary.
    low = np.r_[-np.inf, thresholds][None, None, None, :, None]
    high = np.r_[thresholds, np.inf][None, None, None, :, None]
    margins = np.minimum(last - low, high - last) - case.adc_error

    def witness(flat):
        s, c, i, j, pre = idx = tuple(map(int, np.unravel_index(flat, last.shape)))
        # The lower supply always wins the tie in normalized units.
        ident = f"c{8 * s + 2 * c:04d}"
        row = next(batch.records([ident]))
        return dict(
            corner=row,
            before=limits.ORDER[i],
            after=limits.ORDER[j],
            pre=pre,
            schedule=timing.copy(),
            samples=[[float(p[idx]), float(h[idx])] for p, h in samples],
        )

    return dict(
        corner_count=8 * len(batch.z),
        trials=2 * int(last.size),
        max_error=float(errors.max()),
        min_margin=float(margins.min()),
        witnesses=dict(error=witness(errors.argmax()), margin=witness(margins.argmin())),
    )


def _physical(row):
    """Scalar independent DC reduction. Never use precomputed targets or tau."""
    if type(row) is not dict or row.get("shape") not in limits.SHAPES:
        raise ValueError("corner")

    def number(x, zero=False):
        if not _finite(x) or x < 0 or (not zero and x == 0):
            raise ValueError("corner")
        return float(x)

    def pair(key):
        pair = row.get(key)
        if type(pair) is not list or len(pair) != 2:
            raise ValueError("corner")
        return number(pair[0]), number(pair[1])

    d1, d2 = pair("driver_k")
    l1, l2 = pair("legacy_k")
    a, b, x, adc, cap, pad = (
        number(row.get(k)) for k in ("a_k", "b_k", "x_k", "adc_k", "c_pf", "adc_pf")
    )
    extra = number(row.get("extra_pf"), True)
    number(row.get("supply_v"))
    ga = 1 / (a + 1 / (1 / d1 + 1 / l1))
    gb = 1 / (b + 1 / (1 / d2 + 1 / l2))
    mix = 1 / (ga + gb + (1 / x if row["shape"] == "shunt" else 0))
    ro = mix + (x if row["shape"] == "isolated" else 0)
    z = 1 / (1 / ro + 1 / adc)

    def target(state):
        injection = int(state[0]) * ga * l1 / (l1 + d1) + int(state[1]) * gb * l2 / (l2 + d2)
        return injection * mix * adc / (adc + ro)

    return target, z, cap + pad + extra


def measure_case(case: dict) -> list:
    """Replay one physical stimulus using scalar mode amplitudes, not stored data."""
    if type(case) is not dict or set(case) != {
        "corner",
        "before",
        "after",
        "pre",
        "schedule",
        "samples",
    }:
        raise ValueError("stimulus")
    before, after, pre = case["before"], case["after"], case["pre"]
    if (
        before not in limits.ORDER
        or after not in limits.ORDER
        or type(pre) is not int
        or pre not in (0, 1)
    ):
        raise ValueError("stimulus")
    timing = _schedule(case["schedule"])
    target, z, cp = _physical(case["corner"])
    end = target(after)
    a = 1000 / (z * cp)
    b = 1000 / (timing["ron_k"] * cp)
    c = 1000 / (timing["ron_k"] * timing["hold_pf"])
    # H obeys H'' + (a+b+c) H' + ac (H-end) = 0 and P = H + H'/c.
    delta = math.hypot(a + b - c, 2 * math.sqrt(b * c))
    fast = (a + b + c + delta) / 2
    slow = a * c / fast
    p, h = target(before), float(pre)
    predicted = []
    for i in range(timing["reads"]):
        off = timing["gap_us"] if i else timing["wait_us"]
        p = end + (p - end) * math.exp(-a * off)
        slope = c * (p - h)
        u = (slope + fast * (h - end)) / delta * math.exp(-slow * timing["window_us"])
        v = -(slope + slow * (h - end)) / delta * math.exp(-fast * timing["window_us"])
        h = end + u + v
        p = h - (slow * u + fast * v) / c
        if not math.isfinite(p) or not math.isfinite(h):
            raise ArithmeticError("nonfinite_sample")
        predicted.append([p, h])
    return predicted
