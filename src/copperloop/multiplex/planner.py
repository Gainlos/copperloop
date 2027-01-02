"""Standalone development participant. Read one public JSON specification on stdin.

The planner samples resistor endpoints; its suggestions are not certificates.
Only NumPy and the Python standard library are needed. No file or network I/O.
"""

from __future__ import annotations

import json
import math
import sys
from itertools import product
from statistics import median

import numpy as np

GATES = ("span", "headroom", "gap", "fault", "legacy", "glitch", "settle")
MODES = ("fixed", "middle", "joint")
SHAPES = ("shunt", "isolated")


def _require(ok, code):
    if not ok:
        raise ValueError(code)


def _number(x):
    return type(x) in (int, float) and abs(x) <= 1e9 and math.isfinite(x)


def _pair(x):
    return type(x) is list and len(x) == 2 and all(_number(v) for v in x) and 1e-9 <= x[0] <= x[1]


def _validate(s):
    wanted = {
        "fixture",
        "supply_v",
        "res_scale",
        "cap_scale",
        "resistors_k",
        "capacitors_pf",
        "sites",
        "shapes",
        "mode",
        "budget",
    }
    _require(type(s) is dict and s.keys() == wanted, "spec")
    _require(
        s["mode"] in MODES and type(s["budget"]) is int and 0 <= s["budget"] <= 10**9, "policy"
    )
    _require(all(_pair(s[k]) for k in ("supply_v", "res_scale", "cap_scale")), "tolerances")
    for name, size in (("resistors_k", 64), ("capacitors_pf", 32)):
        values = s[name]
        _require(
            type(values) is list
            and 1 <= len(values) <= size
            and all(type(v) is int and 0 < v <= 10**6 for v in values)
            and len(set(values)) == len(values),
            "catalog",
        )
    shapes = s["shapes"]
    _require(
        type(shapes) is list
        and 1 <= len(shapes) <= 2
        and all(t in SHAPES for t in shapes)
        and len(shapes) == len(set(shapes)),
        "shapes",
    )
    sites = s["sites"]
    _require(type(sites) is dict and set(sites) in ({"A"}, {"A", "B"}), "assemblies")
    for opts in sites.values():
        _require(type(opts) is list and 0 < len(opts) <= 64, "locations")
        seen = set()
        for v in opts:
            _require(
                type(v) is list
                and len(v) == 2
                and type(v[0]) is int
                and 0 < v[0] <= 10**6
                and v[0] not in seen
                and _number(v[1])
                and v[1] >= 0,
                "location",
            )
            seen.add(v[0])
    f = s["fixture"]
    intervals = {"driver", "legacy_k", "adc_k", "adc_pf"}
    scalars = {
        "min_high",
        "max_high",
        "decoded_gap",
        "fault_ua",
        "legacy_shift",
        "pulse_us",
        "max_excursion",
        "sample_us",
        "residual",
        "adc_error",
    }
    _require(type(f) is dict and f.keys() - {"name"} == intervals | scalars, "fixture")
    _require(type(f.get("name", "")) is str, "fixture")
    _require(
        all(_pair(f[k]) for k in intervals)
        and all(_number(f[k]) and f[k] >= 1e-9 for k in scalars)
        and f["min_high"] < f["max_high"] < 1
        and f["pulse_us"] < f["sample_us"],
        "limits",
    )


def _endpoints(s, midpoint):
    f = s["fixture"]
    axes = (
        f["driver"],
        f["legacy_k"],
        s["res_scale"],
        f["driver"],
        f["legacy_k"],
        s["res_scale"],
        s["res_scale"],
        f["adc_k"],
    )
    if midpoint:
        return np.array([[sum(v) / 2 for v in axes]], float).T
    return np.array(list(product(*axes)), float).T


def _port(s, shape, trios, endpoints):
    """Stamp the source-side currents seen by a voltage-held port.

    Each weighted branch delivers h_i*bit_i - g_i*M, where M is the mixer.
    With an isolator X the mixer equals (P + X*sum(h_i*bit_i))/(1+X*sum(g_i)).
    This also gives the DC port conductance when both GPIO sources are low.
    """
    f = s["fixture"]
    da, la, ka, db, lb, kb, kx, meter = endpoints
    ra, rb, rx = trios.T[:, :, None]
    x = rx * kx

    def branch(d, load, r):
        den = r * (d + load) + d * load
        # short-circuit current, conductance, old-pin response to mixer, open voltage
        return load / den, (load + d) / den, d * load / den, load / (load + d)

    ha, ga, ca, ea = branch(da, la, ra * ka)
    hb, gb, cb, eb = branch(db, lb, rb * kb)
    if shape == "isolated":
        gain = 1 / (1 + x * (ga + gb))
        y = (ga + gb) * gain
        feed = x * gain
    else:
        gain = 1.0
        y = ga + gb + 1 / x
        feed = 0.0
    z = 1 / (y + 1 / meter)
    bit_a = ha * gain * z
    bit_b = hb * gain * z
    both = bit_a + bit_b
    codes = np.stack([np.zeros_like(both), bit_b, bit_a, both], axis=1)
    lower = codes.min(axis=-1)
    upper = codes.max(axis=-1)
    gap = (lower[:, 1:] - upper[:, :-1]).min(axis=-1) - 2 * (f["residual"] + f["adc_error"])
    # With A driven high and B low, P=0 most depresses A. For the opposite
    # pattern P=VDD causes the largest A lift. Repeat with A and B exchanged.
    move_a = ca * np.maximum(ea - feed * ha, gain + feed * hb)
    move_b = cb * np.maximum(eb - feed * hb, gain + feed * ha)
    disturbance = np.maximum(move_a, move_b).max(axis=-1)
    current = 1000 * s["supply_v"][1] * y.max(axis=-1)
    values = np.column_stack([lower[:, 3], 1 - upper[:, 3], gap, current, disturbance])
    targets = [f["min_high"], 1 - f["max_high"], f["decoded_gap"], f["fault_ua"], f["legacy_shift"]]
    slack = (values / targets - 1) * np.array([1, 1, 1, -1, -1])
    # A fixed set of decoding cuts is shared by all positions of this circuit.
    cuts = (upper[:, :-1] + lower[:, 1:]) / 2
    return slack, cuts, z, both


class _Exhausted(Exception):
    pass


def _charge(work, stage, amount):
    # Whole batches only: never silently truncate a catalogue or drop a location.
    if work["used"] + amount > work["budget"]:
        work.update(complete=False, blocked=stage, required_next=amount)
        raise _Exhausted
    work[stage] = amount
    work["used"] += amount


def _circuits(s, work):
    shapes = sorted(s["shapes"])
    grid = sorted(s["resistors_k"])
    _charge(work, "midpoint", len(grid) ** 3 * len(shapes))
    triples = np.array(list(product(grid, repeat=3)), float)
    midpoint = _endpoints(s, True)
    keep = {}
    for shape in shapes:
        slack, *_ = _port(s, shape, triples, midpoint)
        keep[shape] = triples[(slack >= 0).all(axis=1)]
    full = _endpoints(s, False)
    work["surviving_midpoint"] = sum(map(len, keep.values()))
    _charge(work, "corners", work["surviving_midpoint"] * full.shape[1])
    rows = []
    for shape, trios in keep.items():
        for i in range(0, len(trios), 256):
            batch = trios[i : i + 256]
            slack, cuts, z, amplitude = _port(s, shape, batch, full)
            for j in np.flatnonzero((slack >= 0).all(axis=1)):
                rows.append(
                    (
                        (shape, *map(int, batch[j])),
                        slack[j].copy(),
                        cuts[j].copy(),
                        z[j].copy(),
                        amplitude[j].copy(),
                    )
                )
    work["surviving_static"] = len(rows)
    work["recipes"] = len(rows) * len(s["capacitors_pf"])
    return rows


def _locations(s, estimate):
    axes = []
    for assembly in sorted(s["sites"]):
        opts = s["sites"][assembly]
        if estimate:
            guess = 0.0 if s["mode"] == "fixed" else median(v[1] for v in opts)
            axes.append([(0, float(guess))])
        else:
            axes.append(sorted((number, float(load)) for number, load in opts))
    return list(product(*axes))


def _dynamic(s, loads, cap, z, amplitude):
    """Sample the full correlated corner vector at each distinct extra load."""
    f = s["fixture"]
    cold = f["adc_pf"][0] + cap * s["cap_scale"][0] + loads
    hot = f["adc_pf"][1] + cap * s["cap_scale"][1] + loads
    fast = cold[:, None] * z[None, :] * 1e-3
    slow = hot[:, None] * z[None, :] * 1e-3
    peak = np.max(-np.expm1(-f["pulse_us"] / fast) * amplitude, axis=1)
    tail = np.max(np.exp(-f["sample_us"] / slow) * amplitude, axis=1)
    return np.column_stack([1 - peak / f["max_excursion"], 1 - tail / f["residual"]])


def _trials(s, work, rows, locked=None, estimate=False):
    choices = _locations(s, estimate)
    _charge(
        work,
        "estimates" if estimate else "placements",
        len(choices) * (1 if locked else work["recipes"]),
    )
    # Rank by worst relative margin, then location cost and deterministic IDs.
    choices.sort(key=lambda site: (sum(loc[0] for loc in site), site))
    loads, inverse = np.unique(
        np.array([[loc[1] for loc in option] for option in choices]), return_inverse=True
    )
    inverse = inverse.reshape(len(choices), -1)
    best = None
    for item in rows:
        triple, static, cuts, z, amplitude = item
        if locked and triple != locked[:-1]:
            continue
        for c in [locked[-1]] if locked else sorted(s["capacitors_pf"]):
            recipe = (*triple, c)
            dynamics = _dynamic(s, loads, c, z, amplitude)
            worst = np.minimum(static.min(), dynamics.min(axis=1)[inverse].min(axis=1))
            score = np.round(worst, 12)
            # An exactly feasible point beats a sub-rounding negative margin.
            eligible = worst >= 0
            ranked = np.where(eligible, score, -np.inf) if eligible.any() else score
            k = int(np.argmax(ranked))
            ids = tuple(row[0] for row in choices[k])
            rank = (not bool(eligible[k]), -float(score[k]), sum(ids), ids, recipe)
            if best is not None and best[0] <= rank:
                continue
            detail = {}
            for assembly, point, index in zip(
                sorted(s["sites"]), choices[k], inverse[k], strict=True
            ):
                margins = np.r_[static, dynamics[index]]
                detail[assembly] = dict(
                    number=point[0] if not estimate else None,
                    extra_pf=point[1],
                    failed=[key for key, m in zip(GATES, margins, strict=True) if m < 0],
                    relative_slack=dict(zip(GATES, np.round(margins, 12).tolist(), strict=True)),
                )
            best = (
                rank,
                dict(
                    design=list(recipe),
                    thresholds=np.round(cuts, 12).tolist(),
                    predicted_pass=bool(worst[k] >= 0),
                    min_slack=float(score[k]),
                    sites=detail,
                ),
            )
    return best[1]


def plan(spec):
    """Choose one BOM and thresholds, with a position for each declared assembly."""
    _validate(spec)
    work = dict(
        budget=spec["budget"],
        used=0,
        midpoint=0,
        corners=0,
        estimates=0,
        placements=0,
        complete=True,
    )
    result = dict(
        mode=spec["mode"],
        status="no_candidate",
        design=None,
        positions={},
        cost=None,
        thresholds=None,
        estimate=None,
        lock=None,
        work=work,
    )
    try:
        rows = _circuits(spec, work)
        if not rows:
            result["reason"] = "no_static_candidate"
            return result
        locked = None
        if spec["mode"] != "joint":
            result["lock"] = _trials(spec, work, rows, estimate=True)
            locked = tuple(result["lock"]["design"])
        pick = _trials(spec, work, rows, locked=locked)
        positions = {key: row["number"] for key, row in pick["sites"].items()}
        result.update(
            status="proposed",
            design=pick.pop("design"),
            positions=positions,
            thresholds=pick.pop("thresholds"),
            cost=sum(positions.values()),
            estimate=pick,
        )
    except _Exhausted:
        result["status"] = "budget_exhausted"
    return result


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "duplicate_key")
    return result


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(1_048_577)
        _require(0 < len(raw) <= 1_048_576, "request_size")
        request = json.loads(raw, object_pairs_hook=_unique)
        answer = plan(request)
        print(json.dumps(answer, sort_keys=True, allow_nan=False, separators=(",", ":")))
    except (ValueError, ArithmeticError, RecursionError):
        print('{"status":"invalid_input"}')
        raise SystemExit(2) from None
