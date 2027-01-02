"""Verify the original measurement and simulator inputs on a different host.

Replay the unmodified simulation first. Allow narrowly scoped floating-point
differences in *derived* circuit readings only. A successful replay can still
describe an electrical failure, simulator disagreement or unresolved task.
"""

import json
import math
from fractions import Fraction

from copperloop.multiplex import limits, nodal, screen, spice


def _need(ok):
    if not ok:
        raise ValueError("numeric_replay")


def _same(saved, expected):
    """Canonical JSON equality also distinguishes booleans, integers and floats."""

    def dump(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

    _need(dump(saved) == dump(expected))


def _near(a, b, steps, scale=None):
    _need(type(a) is float and type(b) is float and math.isfinite(a) and math.isfinite(b))
    if a == 0 or b == 0:
        _same(a, b)
        return
    _need((a < 0) == (b < 0))
    mag = max(abs(a), abs(b)) if scale is None else scale
    _need(abs(a - b) <= steps * math.ulp(mag))


def _criteria(case, metrics):
    minima = (case.min_high, 1 - case.max_high, case.decoded_gap)
    maxima = (case.fault_ua, case.legacy_shift, case.max_excursion, case.residual)
    return [
        (metrics[name] / limit - 1) * (1 if i < 3 else -1)
        for i, (name, limit) in enumerate(zip(limits.GATES, minima + maxima, strict=True))
    ]


def _gates(case, saved):
    margins = _criteria(case, saved["metrics"])
    _same(saved["failures"], [k for k, m in zip(limits.GATES, margins, strict=True) if m < 0])
    return min(margins)


def _bounds(case, saved, local):
    # The only platform math functions used by the analytic assessment are
    # exp and expm1. Use the original reading in the original slack formula.
    adjusted = local["metrics"].copy()
    for key in ("glitch", "settle"):
        value = saved["metrics"][key]
        _near(value, adjusted[key], 8)
        adjusted[key] = value
    _same(saved, local | dict(metrics=adjusted, min_slack=_gates(case, saved)))


def _corner(case, saved, local, targets):
    # IDs, every physical stimulus, baseline arithmetic and tolerance endpoints
    # are exact. Voltages, clamped currents and time constants use a linear solve.
    changed = {"dc", "clamp", "tau_us", "glitch", "settle"}
    _same(saved, local | {"targets": targets} | {k: saved[k] for k in changed})
    _need(saved["dc"].keys() == local["dc"].keys())
    _need(saved["clamp"].keys() == local["clamp"].keys())
    for state in limits.ORDER:
        for a, b in zip(saved["dc"][state], local["dc"][state], strict=True):
            _near(a, b, 16)
    # A clamped current can be a small difference of large branch currents.
    # Use this corner's own full-scale current, not the near-zero difference.
    fullscale = abs(local["clamp"]["1"]["00"][2])
    for rail in ("0", "1"):
        _need(saved["clamp"][rail].keys() == local["clamp"][rail].keys())
        for state in limits.ORDER:
            a, b, i = saved["clamp"][rail][state]
            x, y, j = local["clamp"][rail][state]
            _near(a, x, 16)
            _near(b, y, 16)
            _near(i, j, 16, fullscale)
            _need((abs(i) > case.fault_ua) == (abs(j) > case.fault_ua))
    _near(saved["tau_us"], local["tau_us"], 16)
    # Recompute exponentials on the recorded tau, so propagation through a
    # very small residual does not require a broad relative error allowance.
    swing = saved["dc"]["11"][2] - saved["dc"]["00"][2]
    pulse = -swing * math.expm1(-case.pulse_us / saved["tau_us"])
    residual = swing * math.exp(-case.sample_us / saved["tau_us"])
    _near(saved["glitch"], pulse, 8)
    _near(saved["settle"], residual, 8)
    for key, limit in (("glitch", case.max_excursion), ("settle", case.residual)):
        _need((saved[key] > limit) == (local[key] > limit))


def _objective(target, w, row):
    """Exact rational evidence of a tie, using only the physical inputs.

    For the two dynamic targets, equal DC swing *and* time constant suffice.
    No tolerance-based nearness is used as a substitute for a tie.
    """
    q = Fraction
    x = q(row["x_k"])
    g = []
    source = []
    resistance = []
    for i, part in enumerate(("a_k", "b_k")):
        d = q(row["driver_k"][i])
        load = q(row["legacy_k"][i])
        z = d * load / (d + load)
        resistance.append(z)
        source.append(load / (d + load))
        g.append(1 / (q(row[part]) + z))
    isolated = row["shape"] == "isolated"
    gain = 1 / (1 + x * sum(g)) if isolated else q(1)
    conductance = gain * sum(g) + (0 if isolated else 1 / x)
    output = 1 / (conductance + 1 / q(row["adc_k"]))
    total_c = sum(q(row[k]) for k in ("c_pf", "adc_pf", "extra_pf"))
    tau = output * total_c / 1000
    if target in ("fast", "slow"):
        return tau
    bits = w["state"]
    _need(bits in limits.ORDER)
    active = [source[j] * int(bits[j]) for j in (0, 1)]
    current = sum(active[j] * g[j] for j in (0, 1))
    port = output * gain * current
    if target in ("glitch", "settle"):
        return port, tau
    if target in ("fault", "legacy"):
        _need(w["rail"] in ("0", "1"))
        voltage = int(w["rail"])
        if target == "fault":
            return abs(conductance * voltage - gain * current) * q(row["supply_v"])
        _need(w["pin"] in ("A", "B"))
        j = ("A", "B").index(w["pin"])
        mixer = gain * (voltage + x * current) if isolated else voltage
        return abs((mixer - active[j]) * resistance[j] * g[j])
    return port


def _witnesses(case, design, extra, saved, local, requests):
    _need(saved.keys() == local.keys())
    grouped = {}
    for target, ref in local.items():
        w = saved[target]
        _need(w.keys() == ref.keys() and type(w["corner"]) is str)
        if target not in ("fault", "legacy"):
            _same(w, ref | dict(corner=w["corner"]))
        grouped.setdefault(w["corner"], []).append(target)
    _same([r["id"] for r in requests], sorted(grouped))
    wanted = set(grouped) | {w["corner"] for w in local.values()}
    # Rebuild the selected IDs in their actual locations among all 2048 corners.
    canonical = {r["id"]: r for r in nodal.corners(case, design, extra) if r["id"] in wanted}
    _need(wanted == canonical.keys())
    records = {}
    for r in requests:
        tag = r["id"]
        _corner(case, r, canonical[tag], grouped[tag])
        records[tag] = r
    for target, ref in local.items():
        chosen = saved[target]
        if chosen != ref:
            _need(
                _objective(target, ref, canonical[ref["corner"]])
                == _objective(target, chosen, canonical[chosen["corner"]])
            )
    return records


def _same_current(peak, current, supply):
    """Both products must be possible roundings of the very same binary float.

    Reversing the two multiplications places the original source current
    within a few adjacent doubles. A missed inverse is conservatively refused.
    """
    _need(type(current) is float and math.isfinite(current) and current > 0)
    lo = hi = peak / 1000 / supply
    for _ in range(6):
        for candidate in (lo, hi):
            if candidate * supply * 1000 == peak and candidate * 1000 * supply == current:
                return
        lo, hi = math.nextafter(lo, -math.inf), math.nextafter(hi, math.inf)
    raise ValueError("incompatible_current")


def _dominates(samples, endpoint):
    """A selected witness must also dominate every *saved* corner reading."""
    metrics = endpoint["metrics"]
    for sample in samples:
        _need(endpoint["tau_us"][0] <= sample["tau_us"] <= endpoint["tau_us"][1])
        _need(all(sample[k] <= metrics[k] for k in ("glitch", "settle")))
        for state, band in zip(limits.ORDER, endpoint["bands"], strict=True):
            _need(band[0] <= sample["dc"][state][2] <= band[1])
            for rail in ("0", "1"):
                a, b, i = sample["clamp"][rail][state]
                for measured, old in zip((a, b), sample["baseline"][state], strict=True):
                    _need(abs(measured - old) <= metrics["legacy"])
                if abs(i) > metrics["fault"]:
                    # The same physical peak can differ after reordering products.
                    _same_current(abs(i), metrics["fault"], sample["supply_v"])


def _endpoint(case, saved, local, records):
    """Rebuild the saved extrema, thresholds and status from the archived rows."""
    w = saved["witnesses"]

    def row(target):
        return records[w[target]["corner"]]

    bands = []
    for state in limits.ORDER:
        bands.append([row(side + "_" + state)["dc"][state][2] for side in ("low", "high")])
    adjacent = list(zip(bands[:-1], bands[1:], strict=True))
    lower, upper = bands[-1]
    gap = min(v[0] - u[1] for u, v in adjacent) - 2 * (case.adc_error + case.residual)
    legacy = w["legacy"]
    node = row("legacy")
    pin = ("A", "B").index(legacy["pin"])
    state = legacy["state"]
    change = abs(node["clamp"][legacy["rail"]][state][pin] - node["baseline"][state][pin])
    fault = w["fault"]
    peak = abs(row("fault")["clamp"][fault["rail"]][fault["state"]][2])
    # The summary uses i * 1000 * supply; corner rows use i * supply * 1000.
    current = saved["metrics"]["fault"]
    _same_current(peak, current, row("fault")["supply_v"])
    _need((current > case.fault_ua) == (peak > case.fault_ua))
    metrics = dict(
        span=lower,
        headroom=1 - upper,
        gap=gap,
        fault=current,
        legacy=change,
        glitch=row("glitch")["glitch"],
        settle=row("settle")["settle"],
    )
    rebuilt = dict(
        local,
        witnesses=w,
        bands=bands,
        metrics=metrics,
        thresholds=[(a[1] + b[0]) / 2 for a, b in adjacent],
        tau_us=[row("fast")["tau_us"], row("slow")["tau_us"]],
    )
    _same(saved, rebuilt)
    _gates(case, saved)
    _dominates(records.values(), saved)


def audit(profile, design, extra_pf, measurement, requests, simulation) -> bool:
    """True means the original decision and evidence can be replayed, not a pass."""
    try:
        case = limits.validate(profile, design, extra_pf)
        _need(spice.audit(requests, simulation))
        local = screen.assess(case, design, extra_pf)
        _need(measurement.keys() == local.keys() and measurement["status"] == local["status"])
        _bounds(case, measurement["bounds"], local["bounds"])
        observed = measurement["endpoint"]
        endpoint = local["endpoint"]
        records = _witnesses(
            case, design, extra_pf, observed["witnesses"], endpoint["witnesses"], requests
        )
        _endpoint(case, observed, endpoint, records)
        return True
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
        AttributeError,
        RecursionError,
    ):
        return False
