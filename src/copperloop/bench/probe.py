"""Single-design estimates on the public one-pole fixture, with no search or I/O."""

import math
from itertools import product

import numpy as np


def _finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def _check(ok, code):
    if not ok:
        raise ValueError(code)


def _params(spec, design, thresholds, extra_pf, scope):
    _check(type(scope) is str and scope in ("nominal", "endpoints"), "scope")
    _check(type(extra_pf) is int and extra_pf >= 0 and _finite(extra_pf), "extra_pf")
    _check(type(design) is list and len(design) == 5, "design")
    shape, *parts = design
    _check(
        type(shape) is str and shape in ("shunt", "isolated") and shape in spec["shapes"],
        "shape",
    )
    _check(
        all(type(x) is int and x > 0 for x in parts)
        and all(x in spec["resistors_k"] for x in parts[:3])
        and parts[3] in spec["capacitors_pf"],
        "parts",
    )
    _check(
        type(thresholds) is list
        and len(thresholds) == 3
        and all(_finite(x) for x in thresholds)
        and 0 < thresholds[0] < thresholds[1] < thresholds[2] < 1,
        "thresholds",
    )
    f = spec["fixture"]
    axes = (
        [f["driver"], f["legacy_k"]] * 2
        + [spec["res_scale"]] * 3
        + [f["adc_k"], f["adc_pf"], spec["cap_scale"], spec["supply_v"]]
    )
    _check(
        all(len(p) == 2 and all(_finite(x) for x in p) and 0 < p[0] <= p[1] for p in axes),
        "ranges",
    )
    minimum = (f["min_high"], 1 - f["max_high"], f["decoded_gap"])
    maximum = (f["fault_ua"], f["legacy_shift"], f["max_excursion"], f["residual"])
    _check(
        all(
            _finite(v) and v >= 0
            for v in (*minimum, *maximum, f["pulse_us"], f["sample_us"], f["adc_error"])
        ),
        "limits",
    )
    if scope == "nominal":
        corners = np.mean(axes, axis=1, keepdims=True)
    else:
        corners = np.array(list(product(*axes)), dtype=float).T
    return f, minimum, maximum, corners


def _estimate(f, minimum, maximum, corners, design, thresholds, extra_pf):
    # Resistances in kΩ. Each column is one physical unit held fixed across
    # the four logic states, both forced rail levels and every transition.
    da, la, db, lb, ka, kb, kx, meter, port_pf, kc, supply = corners
    shape, a, b, x, cap = design
    bits = np.array([[0, 0, 1, 1], [0, 1, 0, 1]], float)[:, :, None]
    pin_r = np.stack([da, db])
    pulls = np.stack([la, lb])
    pin_z = 1 / (1 / pin_r + 1 / pulls)
    before = bits * (pin_z / pin_r)[:, None, :]
    weight = 1 / (pin_z + np.stack([a * ka, b * kb]))

    # Open-circuit mixer and the series resistance seen looking back from P.
    shunt = shape == "shunt"
    mix_z = 1 / (weight.sum(axis=0) + (1 / (x * kx) if shunt else 0))
    open_v = mix_z * (before * weight[:, None, :]).sum(axis=0)
    source_z = mix_z if shunt else mix_z + x * kx
    steady = open_v * meter / (source_z + meter)
    lo, hi = steady.min(axis=1), steady.max(axis=1)
    reserve = f["adc_error"] + f["residual"]
    gap = min(lo[1:] - hi[:-1]) - 2 * reserve

    # Remove the ADC. Either clamped rail can perturb either original pin.
    fault = legacy = 0.0
    for rail in (0, 1):
        current = (rail - open_v) / source_z
        mixer = open_v + current * mix_z
        delta = (mixer - before) * (pin_z * weight)[:, None, :]
        fault = max(fault, np.max(np.abs(current) * supply * 1000))
        legacy = max(legacy, np.max(np.abs(delta)))

    # With one storage node, the largest same-unit swing bounds every edge.
    tau_us = (cap * kc + port_pf + extra_pf) * 1e-3 / (1 / meter + 1 / source_z)
    swing = steady[3] - steady[0]
    glitch = np.max(-np.expm1(-f["pulse_us"] / tau_us) * swing)
    settle = np.max(np.exp(-f["sample_us"] / tau_us) * swing)

    lower = {"span": lo[3], "headroom": 1 - hi[3], "gap": gap}
    upper = {"fault": fault, "legacy": legacy, "glitch": glitch, "settle": settle}
    failures = [k for k, lim in zip(lower, minimum, strict=True) if lower[k] < lim]
    failures.extend(k for k, lim in zip(upper, maximum, strict=True) if upper[k] > lim)
    clearance = np.minimum(thresholds - hi[:-1], lo[1:] - thresholds)
    if min(clearance) < reserve + f["decoded_gap"] / 2:
        failures.append("thresholds")

    def shown(v):
        _check(math.isfinite(v), "non_finite")
        return round(float(v), 9)

    return {
        "metrics": {k: shown(v) for k, v in (lower | upper).items()},
        "failures": failures,
        "corners": corners.shape[1],
        "bands": [[shown(a), shown(b)] for a, b in zip(lo, hi, strict=True)],
    }


def measure(spec, design, thresholds, extra_pf, scope):
    """Return raw AB bands and seven metrics. Only display values are rounded.

    Nominal uses arithmetic interval midpoints. Endpoints samples all 2^11
    combinations without asserting continuous robustness or hardware safety.
    """
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            params = _params(spec, design, thresholds, extra_pf, scope)
            return _estimate(*params, design, thresholds, extra_pf)
    except (KeyError, TypeError, ArithmeticError) as exc:
        raise ValueError("probe_input") from exc
