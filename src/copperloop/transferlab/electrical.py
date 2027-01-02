"""Passive diagnostic-port fixtures after independent terminal and topology recovery.

Solve Gv=i at DC. For each loaded step, diagonalize C^(-1/2) G C^(-1/2)
and propagate the difference from the opposite equilibrium. kΩ·pF gives ns.
"""

import json
import math
from dataclasses import asdict, dataclass
from itertools import product

import numpy as np

SCHEMA = "transferlab.port.v1"
GRID = (100, 120, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200, 1500, 1800, 2200)
DIGITS = 9
EDGE = 1e-7


@dataclass(frozen=True)
class _Fixture:
    line_k: float
    drivers_k: tuple[float, ...]
    loads_k: tuple[float, float]
    pad_pf: tuple[float, float]
    high_min: float
    high_max: float
    separation: float
    max_loading: float
    max_short: float
    deadline_ns: float


_FIXTURES = {
    "cc": _Fixture(
        5.1,
        (10.0, 22.0, 56.0),
        (2000.0, 10000.0),
        (10.0, 50.0),
        0.66,
        0.85,
        0.05,
        0.01,
        0.03,
        60000.0,
    ),
    "pull": _Fixture(
        10.0, (0.02, 0.08), (1000.0, 4700.0), (10.0, 40.0), 0.50, 0.72, 0.45, 0.025, 0.05, 25000.0
    ),
}


def _validate(kind, channels):
    if type(kind) is not str or kind not in _FIXTURES:
        raise ValueError("expected cc or pull")
    if type(channels) is not list or len(channels) != (2 if kind == "cc" else 1):
        raise ValueError("wrong number of independent channels")
    for item in channels:
        if (
            type(item) is not dict
            or set(item) != {"series_k", "shunt_k"}
            or any(type(v) is not int or v not in GRID for v in item.values())
        ):
            raise ValueError("expected a pair of integer resistor values in kΩ")


def _round(value):
    number = round(float(value), DIGITS)
    if not math.isfinite(number):
        raise ArithmeticError("non-finite observation")
    return number or 0.0


def _gate(value, op, limit, *cases):
    measured = _round(value)
    margin = _round((limit - measured) if op == "<=" else (measured - limit))
    status = "unresolved" if abs(margin) <= EDGE else ("failed" if margin < 0 else "passed")
    return dict(value=measured, op=op, limit=limit, margin=margin, status=status, cases=list(cases))


def _propagate(g, caps, delta, times):
    """Two observation times per step, one per node. No fitted time constants."""
    scale = np.sqrt(caps)
    operator = g / (scale[:, :, None] * scale[:, None, :])
    rates, modes = np.linalg.eigh(operator)
    if not np.all(np.isfinite(rates) & (rates > 0)):
        raise ArithmeticError("singular passive network")
    initial = np.einsum("nki,nk->ni", modes, scale * delta)
    with np.errstate(under="ignore"):
        decay = np.exp(-times[:, :, None] * rates[:, None, :])
    return np.einsum("nki,nki,ni->nk", modes, decay, initial) / scale


def _channel(kind, index, item):
    spec = _FIXTURES[kind]
    # Within a base corner: 8 loaded C pairs, open, short. High and low are
    # always adjacent, even when the driver changes the line's impedance.
    base = list(product((0.95, 1.05), (0.99, 1.01), (0.99, 1.01), spec.drivers_k))
    loads = list(product(spec.loads_k, (10.0, 50.0), spec.pad_pf)) + [
        (math.inf, 0.0, 0.0),
        (0.0, 0.0, 0.0),
    ]
    line, series, shunt, driver = np.repeat(base, 2 * len(loads), axis=0).T
    line *= spec.line_k
    series *= item["series_k"]
    shunt *= item["shunt_k"]
    load, c1, c2 = np.tile(np.repeat(loads, 2, axis=0), (len(base), 1)).T
    rows = np.arange(len(line))
    high = rows % 2 == 0
    short = load == 0
    opened = np.isinf(load)
    loaded = c1 > 0
    active = high if kind == "cc" else ~high
    gd = active / driver
    ground_or_rail = 1 / line
    original_g = gd + ground_or_rail
    source = gd if kind == "cc" else ground_or_rail
    baseline = source / original_g

    gs = 1 / series
    g = np.zeros((len(rows), 2, 2))
    g[:, 0, 0] = original_g + gs
    g[:, 1, 1] = gs + 1 / shunt + np.divide(1.0, load, out=np.zeros_like(load), where=loaded)
    g[:, 0, 1] = g[:, 1, 0] = -gs
    # Dirichlet pad=0, with the entire feed conductance still loading the pin.
    g[short, 0, 1] = g[short, 1, 0] = 0.0
    g[short, 1, 1] = 1.0
    rhs = np.column_stack((source, np.zeros_like(source)))
    dc = np.linalg.solve(g, rhs[:, :, None])[:, :, 0]
    if not np.allclose(np.einsum("nij,nj->ni", g, dc), rhs, atol=1e-12, rtol=1e-12):
        raise ArithmeticError("invalid DC solution")
    caps = np.column_stack((c1, c2))
    times = np.column_stack(
        (1.25 * math.log(10) * c1 / original_g, np.full_like(c1, spec.deadline_ns))
    )
    delta = dc[rows[loaded] ^ 1] - dc[loaded]
    remaining = _propagate(g[loaded], caps[loaded], delta, times[loaded])
    at = np.zeros_like(dc)
    at[loaded] = dc[loaded] + remaining
    residual = np.zeros_like(dc)
    residual[loaded] = np.abs(remaining / delta)
    if not np.all(np.isfinite(residual)):
        raise ArithmeticError("undefined step")

    prefix = f"ch{index}"
    cases = {}
    gates = {}

    def keep(i):
        key = f"{prefix}:{i:04d}"
        if key not in cases:
            mode = "loaded" if loaded[i] else ("open" if opened[i] else "short")
            metrics = dict(line_v=_round(dc[i, 0]), pad_v=_round(dc[i, 1]))
            if loaded[i]:
                metrics.update(legacy_v=_round(at[i, 0]), deadline_v=_round(at[i, 1]))
            cases[key] = dict(
                id=key,
                channel=index,
                kind=kind,
                state="high" if high[i] else "low",
                mode=mode,
                line_k=_round(line[i]),
                driver_k=_round(driver[i]),
                series_k=_round(series[i]),
                shunt_k=_round(shunt[i]),
                load_k=None if opened[i] else _round(load[i]),
                line_pf=_round(c1[i]) if loaded[i] else None,
                pad_pf=_round(c2[i]) if loaded[i] else None,
                legacy_ns=_round(times[i, 0]) if loaded[i] else None,
                deadline_ns=spec.deadline_ns if loaded[i] else None,
                metrics=metrics,
            )
        return key

    def extreme(name, mask, values, op, limit, pair=False):
        ids = rows[mask]
        # Tie on published precision, then take the first stable corner index.
        observed = np.round(values[mask], DIGITS)
        position = np.argmin(observed) if op == ">=" else np.argmax(observed)
        i = ids[position]
        linked = [keep(i), keep(i ^ 1)] if pair else [keep(i)]
        gates[f"{prefix}.{name}"] = _gate(observed[position], op, limit, *linked)

    driven = baseline > 0
    ratio = np.divide(dc[:, 1], baseline, out=np.zeros_like(baseline), where=driven)
    loss = np.divide(baseline - dc[:, 0], baseline, out=np.zeros_like(baseline), where=driven)
    extreme("high_min", loaded & high, ratio, ">=", spec.high_min)
    extreme("high_max", loaded & high, ratio, "<=", spec.high_max)
    extreme("low", loaded & ~high, dc[:, 1], "<=", 0.01)
    extreme("separation", loaded & high, dc[:, 1] - dc[rows ^ 1, 1], ">=", spec.separation, True)
    extreme("loading", loaded & driven, loss, "<=", spec.max_loading)
    extreme("open", opened & driven, loss, "<=", spec.max_loading)
    extreme("short", short & driven, loss, "<=", spec.max_short)
    # At zero excitation there is no voltage ratio. Preserve the unit-source
    # attenuation bound separately from the nonzero DC fault observations.
    extreme("short_bound", short, gs / (gs + original_g), "<=", spec.max_short)
    extreme("legacy", loaded, residual[:, 0], "<=", 0.10)
    extreme("settling", loaded, residual[:, 1], "<=", 0.05)
    counts = dict(loaded=int(loaded.sum()), open=int(opened.sum()), short=int(short.sum()))
    return gates, cases, counts


def evaluate(kind: str, channels: list[dict]) -> dict:
    """Evaluate all discrete corners. Inputs must come from checked board readback."""
    _validate(kind, channels)
    spec = _FIXTURES[kind]
    fixture = {
        key: list(value) if isinstance(value, tuple) else value
        for key, value in asdict(spec).items()
    }
    fixture.update(
        source_v=1.0,
        line_pf=[10.0, 50.0],
        original_tolerance=0.05,
        added_tolerance=0.01,
        isolation="Independent channels, ideal supply and ground; no shared impedance.",
        steps="Opposite DC equilibrium to destination; loaded only. Open and short are DC.",
        scope="Assumed high-Z inputs; no IC, bus protocol, layout or hardware qualification.",
    )
    report = dict(
        schema=SCHEMA,
        kind=kind,
        channels=[item.copy() for item in channels],
        fixture=fixture,
        edge=EDGE,
        digits=DIGITS,
    )
    gates = {}
    cases = {}
    counts = []
    try:
        with np.errstate(all="raise"):
            for i, item in enumerate(channels):
                local, worst, n = _channel(kind, i, item)
                gates.update(local)
                cases.update(worst)
                counts.append(n)
    except (ArithmeticError, np.linalg.LinAlgError):
        return dict(
            **report,
            status="unresolved",
            passed=False,
            failed=[],
            unresolved=["numerical"],
            gates={},
            counts=[],
            extrema=[],
        )
    if kind == "cc":
        left = min((gates[f"ch{i}.high_min"] for i in range(2)), key=lambda g: g["value"])
        right = max((gates[f"ch{i}.high_max"] for i in range(2)), key=lambda g: g["value"])
        gates["cc.spread"] = _gate(
            right["value"] - left["value"], "<=", 0.09, left["cases"][0], right["cases"][0]
        )
    failed = [key for key, gate in gates.items() if gate["status"] == "failed"]
    unresolved = [key for key, gate in gates.items() if gate["status"] == "unresolved"]
    status = "failed" if failed else ("unresolved" if unresolved else "passed")
    return dict(
        **report,
        status=status,
        passed=status == "passed",
        failed=failed,
        unresolved=unresolved,
        gates=gates,
        counts=counts,
        extrema=[cases[key] for key in sorted(cases)],
    )


def _canonical(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _replay(report):
    if type(report) is not dict:
        raise ValueError("invalid report")
    derived = evaluate(report.get("kind"), report.get("channels"))
    if _canonical(derived) != _canonical(report):
        raise ValueError("electrical report differs from recomputation")
    return derived


def audit(report: dict) -> bool:
    """Exact offline replay of an electrical result, not board provenance."""
    try:
        _replay(report)
    except (TypeError, ValueError, RecursionError, OverflowError):
        return False
    return True


def spice_cases(report: dict) -> list[dict]:
    """Return freshly recomputed extreme cases. Never initialize SPICE from metrics."""
    derived = _replay(report)
    if not derived["extrema"]:
        raise ValueError("no resolved operating points")
    return derived["extrema"]
