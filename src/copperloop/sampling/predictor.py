"""Public one-port prediction of the final held-voltage error, in VDD units."""

import math
from itertools import product

import numpy as np

_MAXIMUM = {
    "hold_pf": 100,
    "ron_k": 10,
    "wait_us": 150,
    "window_us": 100,
    "gap_us": 50,
    "reads": 2,
}


def _track(decay, capacitance, schedule):
    """Return the four entries of the finite-Ron tracking matrix in µs.

    For deviations p,h from the new steady level, the track generator is
    [[-decay-u, u], [v, -v]]. Its decay rates have product decay*v.
    """
    switch = 1000.0 / schedule["ron_k"]
    u, v = switch / capacitance, switch / schedule["hold_pf"]
    width = schedule["window_us"]
    split = np.hypot(decay + u - v, 2 * np.sqrt(u * v))
    fast = (decay + u + v + split) / 2
    slow = decay * v / fast  # Avoid cancellation between very different rates.
    # exp(A*t) = exp(-fast*t) I + (A + fast I) * divided_difference.
    tail = np.exp(-fast * width)
    scale = np.exp(-slow * width) * -np.expm1(-split * width) / split
    return tail + (v - slow) * scale, u * scale, v * scale, tail + (decay + u - slow) * scale


def estimate(planner, spec, design, extra_pf, schedule) -> float:
    """Exact endpoint maximum for a fixed design and schedule in this linear model.

    At each corner, final H error is a*(before-after) + b*(pre-after).
    Both coefficients are nonnegative: waiting and holding have diagonal
    nonnegative transfer matrices, and the coupled track is a positive system.
    All four AB equilibria lie in [0, V11], with V11 <= 1 by passivity.
    Hence the absolute error is bounded by a*V11 + b, attained at 11 -> 00
    with H precharged to 1. This accounts for all 32 stimuli without mixing
    values from different physical units.
    """
    if (
        type(schedule) is not dict
        or schedule.keys() != _MAXIMUM.keys()
        or any(
            type(schedule[k]) is not int or not 1 <= schedule[k] <= n for k, n in _MAXIMUM.items()
        )
    ):
        raise ValueError("schedule")
    if (
        type(design) not in (tuple, list)
        or len(design) != 5
        or design[0] not in ("shunt", "isolated")
        or any(type(v) is not int or v <= 0 for v in design[1:])
    ):
        raise ValueError("design")
    if type(extra_pf) not in (int, float) or not math.isfinite(extra_pf) or extra_pf < 0:
        raise ValueError("extra_pf")

    shape, a, b, x, cap = design
    ends = planner._endpoints(spec, False)
    _, _, z, full = planner._port(spec, shape, np.array([[a, b, x]], float), ends)
    # 256 resistor endpoints crossed with the 8 C1, ADC C and supply
    # combinations. Both supply rails give identical normalized coefficients.
    factors = product(spec["cap_scale"], spec["fixture"]["adc_pf"], spec["supply_v"])
    cp = np.array([cap * k + adc + extra_pf for k, adc, _ in factors], float)[:, None]
    with np.errstate(under="ignore"):
        decay = 1000.0 / (z * cp)
        pp, ph, hp, hh = _track(decay, cp, schedule)
        p = full * np.exp(-decay * schedule["wait_us"])
        h1 = hp * p + hh
        if schedule["reads"] == 1:
            return float(h1.max())
        # Discard the first sample, retaining both capacitor voltages.
        p2 = (pp * p + ph) * np.exp(-decay * schedule["gap_us"])
        return float((hp * p2 + hh * h1).max())
