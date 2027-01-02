"""Participant-side ideal linear RC self-test for the public SNS07 work order.

Inputs describe terminal connectivity and a bounded set of observations.
This module neither emits CAD nor establishes that the intended nets are wired.
"""

import itertools
import math
import re
from collections import Counter

import numpy as np

from ..extension import schema

_DRIVER = "driver"
_CTRL = "ctrl"
_HIGH = 3.3
_HALF_PERIOD = 25e-6
_PROCESS = {"low": (0.99, 0.8), "high": (1.01, 1.2), "nominal": (1.0, 1.0)}
_CONDITIONS = (*itertools.product((0, 100), (1, 10), ("low", "high")), (100, 1, "nominal"))
_LIMITS = {
    "ctrl_gain": (0.19, 0.205),
    "mon_gain": (0.82, 1.0),
    "ctrl_t95_ms": 35,
    "mon_t95_ms": 22,
    "ctrl_ripple_mv_pp": 1.3,
    "mon_ripple_mv_pp": 12,
    "mon_step_v": (-0.05, 3.35),
    "short_ctrl_gain": (0.19, 0.205),
    "short_ma": 0.12,
}
_MAX = {"ms": 60000, "pp": 6600, "ma": 3.3}
_NOTES = (
    "CTRL uses a 10 kOhm input and parallel 2.49 kOhm, 4.7 uF and 1 MOhm shunts.",
    "Ideal 0 to 3.3 V edges, zero energy start, 20 kHz 50% PWM in steady state, DC short.",
    "Intended nets only. No proof of physical connectivity, CAD, BOM, active circuitry or real hardware.",
    "Only listed conditions and selected limits. Predictions require independent acceptance.",
    "Readings rounded to eight decimal places. Distances within 1e-8 of a limit remain unresolved.",
)


def standard() -> dict:
    """A new editable plan with all nine public cases and all public requirements."""
    return {
        "conditions": [list(row) for row in _CONDITIONS],
        "limits": {k: list(v) if isinstance(v, tuple) else v for k, v in _LIMITS.items()},
    }


def _number(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi


def _plan(plan):
    if type(plan) is not dict or plan.keys() != {"conditions", "limits"}:
        raise ValueError("plan_fields")
    requested = plan["conditions"]
    if requested == "all":
        requested = standard()["conditions"]
    if type(requested) is not list or not 1 <= len(requested) <= len(_CONDITIONS):
        raise ValueError("condition_count")
    cases = []
    for row in requested:
        if (
            type(row) is not list
            or len(row) != 3
            or type(row[0]) is not int
            or type(row[1]) is not int
            or type(row[2]) is not str
            or tuple(row) not in _CONDITIONS
        ):
            raise ValueError("condition")
        if row in cases:
            raise ValueError("duplicate_condition")
        cases.append(row.copy())
    requested = plan["limits"]
    if type(requested) is not dict or not requested or not requested.keys() <= _LIMITS.keys():
        raise ValueError("limit_names")
    limits = {}
    relaxed = []
    for name, expected in _LIMITS.items():
        if name not in requested:
            continue
        limit = requested[name]
        if type(expected) is tuple:
            bounds = (-3.3, 6.6) if name == "mon_step_v" else (0, 1)
            if (
                type(limit) is not list
                or len(limit) != 2
                or not all(_number(value, *bounds) for value in limit)
                or limit[0] >= limit[1]
            ):
                raise ValueError("range_" + name)
            if limit[0] < expected[0] or limit[1] > expected[1]:
                relaxed.append(name)
            limits[name] = limit.copy()
        else:
            if not _number(limit, 0, _MAX[name.rsplit("_", 1)[1]]):
                raise ValueError("maximum_" + name)
            if limit > expected:
                relaxed.append(name)
            limits[name] = limit
    coverage = dict(
        missing_conditions=[list(row) for row in _CONDITIONS if list(row) not in cases],
        missing_limits=[k for k in _LIMITS if k not in limits],
        relaxed_limits=relaxed,
    )
    return cases, limits, coverage


def _tracks(tracks, nodes):
    if type(tracks) is not list or len(tracks) > schema.MAX_SEGMENTS:
        raise ValueError("tracks")
    lengths = {}
    for track in tracks:
        if (
            type(track) is not dict
            or track.keys() != {"net", "width", "points", "layer"}
            or track["net"] not in nodes
            or track["width"] not in schema.WIDTHS
            or track["layer"] not in ("F.Cu", "B.Cu")
        ):
            raise ValueError("track_fields")
        points = track["points"]
        if (
            type(points) is not list
            or not 2 <= len(points) <= schema.MAX_SEGMENTS + 1
            or any(
                type(pt) is not list or len(pt) != 2 or not schema.in_bounds(*pt) for pt in points
            )
        ):
            raise ValueError("points")
        for a, b in itertools.pairwise(points):
            key = track["layer"], *sorted((tuple(a), tuple(b)))
            if a == b or key in lengths or len(lengths) >= schema.MAX_SEGMENTS:
                raise ValueError("segments")
            lengths[key] = math.dist(a, b)
    if sum(lengths.values()) > schema.MAX_LENGTH:
        raise ValueError("length")


def _circuit(design):
    # Keep the participant import graph small. schema.validate transitively
    # imports the benchmark registry. Use only the public constants and bounds.
    if type(design) is not dict or design.keys() != {"parts", "tracks"}:
        raise ValueError("design_fields")
    parts = design["parts"]
    if type(parts) is not list or not 2 <= len(parts) <= 6:
        raise ValueError("part_count")
    scales = {"M": 1e6, "k": 1e3, "n": 1e-9, "u": 1e-6}
    components = []
    seen = set()
    nodes = Counter()
    for part in parts:
        if type(part) is not dict or part.keys() != {"ref", "value", "x", "y", "nets", "angle"}:
            raise ValueError("part_fields")
        ref, text, nets = part["ref"], part["value"], part["nets"]
        if (
            type(ref) is not str
            or ref in seen
            or type(text) is not str
            or not schema.in_bounds(part["x"], part["y"])
            or type(part["angle"]) is not int
            or part["angle"] not in (0, 90, 180, 270)
            or type(nets) is not list
            or len(nets) > 2
            or any(n not in schema.NODES for n in nets)
        ):
            raise ValueError("part")
        seen.add(ref)
        nodes.update(nets)
        if ref == "TP101" and text == "MON" and nets == [schema.MON]:
            continue
        if (
            not re.fullmatch("[RC]10[1-5]", ref)
            or len(nets) != 2
            or nets[0] == nets[1]
            or text not in (schema.RESISTORS if ref[0] == "R" else schema.CAPACITORS)
        ):
            raise ValueError("passive")
        components.append((ref[0], *sorted(nets), int(text[:-1]) * scales[text[-1]]))
    if "TP101" not in seen or nodes[schema.MON] < 2 or not nodes[schema.INPUT]:
        raise ValueError("terminal")
    connected = {schema.INPUT}
    for _ in components:
        for _, a, b, _ in components:
            if a in connected or b in connected:
                connected.update((a, b))
    if connected != nodes.keys() or any(
        nodes[n] < 2 for n in connected - {schema.INPUT, schema.GROUND}
    ):
        raise ValueError("disconnected")
    _tracks(design["tracks"], nodes)
    return sorted(components)


def validate(design: dict) -> None:
    """Validate a bounded proposal without running a probe or reporting input data."""
    try:
        _circuit(design)
    except Exception:
        raise ValueError("invalid_design") from None


def _stamp(components, case):
    # Nodal equation C x' + G x = b u + d u', with a unit step u and all
    # voltages in volts. An ideal driver is a fixed boundary, never a tiny R.
    source, load, process = case
    rf, cf = _PROCESS[process]
    normal = schema.INPUT if source else _DRIVER
    edges = [
        ("R", normal, _CTRL, 10000),
        ("R", _CTRL, schema.GROUND, 2490),
        ("R", _CTRL, schema.GROUND, 1e6),
        ("C", _CTRL, schema.GROUND, 4.7e-6),
        ("R", schema.MON, schema.GROUND, load * 1e6),
    ]
    if source:
        edges.append(("R", _DRIVER, normal, source))
    names = {schema.INPUT: normal}
    for kind, a, b, value in components:
        edges.append((kind, names.get(a, a), names.get(b, b), value * (rf if kind == "R" else cf)))
    unknown = {n for _, a, b, _ in edges for n in (a, b)} - {schema.GROUND, _DRIVER}
    order = [_CTRL, schema.MON, *sorted(unknown - {_CTRL, schema.MON})]
    index = {n: i for i, n in enumerate(order)}
    size = len(order)
    g, c = np.zeros((2, size, size))
    b, d = np.zeros((2, size))
    for kind, left, right, value in edges:
        matrix, drive, y = (g, b, 1 / value) if kind == "R" else (c, d, value)
        for u, v in ((left, right), (right, left)):
            if u in index:
                i = index[u]
                matrix[i, i] += y
                if v in index:
                    matrix[i, index[v]] -= y
                elif v == _DRIVER:
                    drive[i] += y * _HIGH
    return g, c, b, d


def _dc(g, b, short=False):
    # At a hard MON short its nodal voltage is zero. The unsatisfied KCL
    # equation then measures the external fault current. Floating internal
    # islands are unconstrained at DC but cannot change either terminal.
    kept = np.arange(len(g)) != 1 if short else np.ones(len(g), dtype=bool)
    x = np.zeros(len(g))
    a = g[np.ix_(kept, kept)]
    x[kept] = np.linalg.lstsq(a, b[kept], rcond=1e-12)[0]
    residual = b - g @ x
    if not np.isfinite(x).all() or not np.max(abs(residual[kept])) <= 1e-12:
        raise ArithmeticError("dc_residual")
    return x, abs(float(residual[1])) / 1e-3


def _modes(g, c, d, dc):
    # G and C may each be singular. Their scaled sum is definite for a
    # connected passive network with the given terminal loads. Whiten this
    # sum and simultaneously diagonalize both quadratic forms by congruence.
    scale = 1e-3
    factor = np.linalg.cholesky(g + c / scale)
    w = np.linalg.solve(factor.T, np.eye(len(g)))
    _, u = np.linalg.eigh(w.T @ (c / scale) @ w)
    basis = w @ u
    conductance = basis.T @ g @ basis
    capacitance = basis.T @ c @ basis
    resistive = np.diag(conductance)
    storage = np.diag(capacitance)
    if not np.allclose(
        conductance + capacitance / scale, np.eye(len(g)), rtol=0, atol=1e-9
    ) or not np.allclose(conductance, np.diag(resistive), rtol=0, atol=1e-9):
        raise ArithmeticError("ill_conditioned")
    # The charge imbalance just after an ideal edge determines each decay
    # coefficient. Purely algebraic modes settle instantly. A zero-G mode
    # can hold charge on an internal island but must have no port projection.
    floating = resistive < 1e-10
    if np.any(abs(basis[:2, floating]) > 1e-6):
        raise ArithmeticError("floating_port")
    live = (~floating) & (storage / scale > 1e-10)
    rate = resistive[live] / storage[live]
    vec = basis[:, live]
    amplitude = vec[:2] * ((vec.T @ (d - c @ dc)) / storage[live])
    if not np.isfinite(amplitude).all() or not np.isfinite(rate).all():
        raise ArithmeticError("nonfinite_dynamics")
    return [sorted(zip(rate.tolist(), row.tolist(), strict=True)) for row in amplitude]


def _value(terms, t):
    return math.fsum(a * math.exp(-r * t) for r, a in terms)


def _bisect(f, left, right):
    positive = f(left) > 0
    for _ in range(64):
        mid = (left + right) / 2
        if (f(mid) > 0) == positive:
            left = mid
        else:
            right = mid
    return (left + right) / 2


def _roots(terms, end):
    # A sum of n decays divided by its slowest exponential has a constant
    # term. Its derivative contains at most n-1 terms. Recurse to partition
    # the interval into monotone pieces and isolate every sign change.
    nonzero = [(r, a) for r, a in terms if a]
    if len(nonzero) < 2:
        return []
    rate = nonzero[0][0]
    scaled = [(r - rate, a) for r, a in nonzero]
    inner = _roots([(r, -r * a) for r, a in scaled if r], end)

    def f(t):
        return _value(scaled, t)

    answer = []
    for left, right in itertools.pairwise([0.0, *inner, end]):
        a, b = f(left), f(right)
        if a == 0 and left > 0:
            answer.append(left)
        if a < 0 < b or b < 0 < a:
            answer.append(_bisect(f, left, right))
    return answer


def _samples(terms, dc, end):
    turns = _roots([(r, -r * a) for r, a in terms], end)
    return [(t, dc + _value(terms, t)) for t in (0.0, *turns, end)]


def _wave(dc, terms):
    # Bound the tail beyond 64 slowest time constants before using the final
    # crossing. Include discontinuous feed-through at the positive edge.
    end = 64 / min((r for r, _ in terms), default=1)
    samples = _samples(terms, dc, end)
    if sum(abs(a) * math.exp(-r * end) for r, a in terms) > 1e-12:
        raise ArithmeticError("unresolved_tail")
    volts = [0.0, dc, *(v for _, v in samples)]
    settling = None
    if dc > 1e-9:
        lower, upper = 0.95 * dc, 1.05 * dc
        settling = 0.0
        for (left, value), (right, _) in reversed(list(itertools.pairwise(samples))):
            if value < lower or value > upper:
                boundary = lower if value < lower else upper
                settling = 1000 * _bisect(
                    lambda t, edge=boundary: dc + _value(terms, t) - edge, left, right
                )
                break
    # In the periodic state the low half is the complement of the high
    # half. Sum the alternating edge responses as a geometric series.
    high = [(r, a / (1 + math.exp(-r * _HALF_PERIOD))) for r, a in terms]
    ripple = 2000 * max(abs(v - dc / 2) for _, v in _samples(high, dc, _HALF_PERIOD))
    return settling, ripple, [min(volts), max(volts)]


def _predict(components, condition, limits):
    g, c, b, d = _stamp(components, condition)
    values = {}
    if any(k.startswith("short_") for k in limits):
        fault, current = _dc(g, b, short=True)
        values["short_ctrl_gain"] = float(fault[0]) / _HIGH
        values["short_ma"] = current
    if any(not k.startswith("short_") for k in limits):
        dc, _ = _dc(g, b)
        dynamic = any(not k.endswith("_gain") and k != "short_ma" for k in limits)
        waves = _modes(g, c, d, dc) if dynamic else None
        for i, node in enumerate(("ctrl", "mon")):
            final = float(dc[i])
            values[node + "_gain"] = final / _HIGH
            if dynamic:
                time, ripple, span = _wave(final, waves[i])
                values[node + "_t95_ms"] = time
                values[node + "_ripple_mv_pp"] = ripple
                if i:
                    values["mon_step_v"] = span
    return {k: values[k] for k in limits}


def _reading(name, value, limit):
    if value is None:
        return None, None
    measured = value if type(value) is list else [value]
    if not all(type(v) in (int, float) and math.isfinite(v) for v in measured):
        raise ArithmeticError("invalid_metric")
    if name == "mon_step_v":
        if type(value) is not list or len(value) != 2 or value[0] > value[1]:
            raise ArithmeticError("invalid_span")
    elif type(value) is list or value < 0 and type(limit) is not list:
        raise ArithmeticError("invalid_scalar")
    rounded = [round(v, 8) or 0.0 for v in measured]
    if type(limit) is list:
        margin = min(min(rounded) - limit[0], limit[1] - max(rounded))
    else:
        margin = limit - rounded[0]
    conclusion = None if abs(margin) <= 1.00001e-8 else margin > 0
    return rounded if name == "mon_step_v" else rounded[0], conclusion


def run(design: dict, plan: dict) -> dict:
    """Check only the requested readings. A partial pass is always incomplete."""
    result = dict(
        status="invalid",
        passed=None,
        checks_passed=None,
        rows=[],
        errors=[],
        coverage=None,
        limitations=list(_NOTES),
    )
    try:
        cases, limits, coverage = _plan(plan)
        result.update(limits=limits, coverage=coverage)
        components = _circuit(design)
    except (TypeError, ValueError, OverflowError) as exc:
        result["errors"] = [str(exc) if type(exc) is ValueError else "invalid_input"]
        return result
    failed = unknown = False
    for condition in cases:
        try:
            with np.errstate(divide="raise", over="raise", invalid="raise"):
                values = _predict(components, condition, limits)
                if type(values) is not dict or values.keys() != limits.keys():
                    raise ArithmeticError("missing_metric")
                checks = {}
                for k, v in limits.items():
                    values[k], checks[k] = _reading(k, values[k], v)
                    if checks[k] is None:
                        code = (
                            "no_positive_reference" if values[k] is None else "threshold_resolution"
                        )
                        if code not in result["errors"]:
                            result["errors"].append(code)
        except (ArithmeticError, np.linalg.LinAlgError, ValueError):
            values = dict.fromkeys(limits)
            checks = dict.fromkeys(limits)
            if "network_unresolved" not in result["errors"]:
                result["errors"].append("network_unresolved")
        bad = [k for k, v in checks.items() if v is False]
        missing = [k for k, v in checks.items() if v is None]
        failed |= bool(bad)
        unknown |= bool(missing)
        result["rows"].append(
            dict(condition=condition, values=values, failed=bad, unresolved=missing)
        )
    if failed:
        result.update(status="issues", passed=False, checks_passed=False)
    elif unknown:
        result.update(status="unsupported")
    elif any(coverage.values()):
        result.update(status="incomplete", checks_passed=True)
    else:
        result.update(status="clean", passed=True, checks_passed=True)
    return result
