"""Discrete resistor search for the settled, synthetic TLV7041DBVR fixture."""

from collections import Counter
from itertools import product
from math import isfinite
from typing import NamedTuple

import numpy as np

SOURCE = "TLV7031DBVR"
TARGET = "TLV7041DBVR"
MAX_BUDGET = 12_288_000
DIVIDER = (82, 91, 100, 110, 120)
FEEDBACK = (220, 270, 300, 330, 360, 390, 430, 470)
PULL_UP = (0, 2.2, 3.3, 4.7, 6.8, 8.2, 10, 12, 15, 18, 22, 33, 47, 68, 100)
CHOICES = (DIVIDER, DIVIDER, FEEDBACK, PULL_UP)
LOADS = (47, 68, 100, 150, 220)
Resistors = tuple[int, int, int, int | float]
Load = tuple[int, float]


def _parse(q: object) -> tuple[str, list[Load], Resistors, int]:
    if type(q) is not dict or q.keys() != {"mode", "loads", "initial", "budget"}:
        raise ValueError("Expected exactly mode, loads, initial and budget")
    mode, loads, initial, budget = (q[k] for k in ("mode", "loads", "initial", "budget"))
    if type(mode) is not str or mode not in ("replace", "pull", "nominal", "joint"):
        raise ValueError("Unknown mode")
    if type(budget) is not int or not 0 <= budget <= MAX_BUDGET:
        raise ValueError(f"Budget must be an integer from 0 to {MAX_BUDGET}")
    if type(loads) is not list or len(loads) not in (1, 2):
        raise ValueError("Expected one or two loads")
    parsed = []
    for item in loads:
        if type(item) is not list or len(item) != 2:
            raise ValueError("Expected [load_k, limit_ma]")
        k, limit = item
        if type(k) is not int or k not in LOADS:
            raise ValueError("Unknown MCU load")
        if type(limit) is not float or not isfinite(limit) or limit <= 0:
            raise ValueError("Current limit must be a finite positive float in mA")
        parsed.append((k, limit))
    if (
        type(initial) is not list
        or len(initial) != 5
        or type(initial[0]) is not str
        or initial[0] != SOURCE
    ):
        raise ValueError(f"Expected [{SOURCE}, Rt, Rb, Rf, Ru]")
    for value, allowed in zip(initial[1:], CHOICES, strict=True):
        if type(value) not in (int, float) or value not in allowed:
            raise ValueError("Resistor value outside the specified series")
    return mode, parsed, (initial[1], initial[2], initial[3], initial[4]), budget


class _Corners(NamedTuple):
    v: np.ndarray
    rt_scale: np.ndarray
    rb_scale: np.ndarray
    rf_scale: np.ndarray
    ru_scale: np.ndarray
    rl: np.ndarray
    rd: np.ndarray
    off: np.ndarray
    ib: np.ndarray
    offset: np.ndarray
    hyst: np.ndarray


def _corners(load_k: int, fitted: bool, nominal: bool) -> _Corners:
    """Use one column per physical sample. Both output states share the column."""
    rl = load_k * 1000.0
    if nominal:
        row = (3.3, 1, 1, 1, 1, rl, 100, 0, 0, 0, 0.007)
        return _Corners(*np.array([row], dtype=float).T)
    tolerance = (0.99, 1.01)
    rows = product(
        (3.135, 3.465),
        tolerance,
        tolerance,
        tolerance,
        tolerance if fitted else (1.0,),
        (0.95 * rl, 1.05 * rl),
        (50.0, 200.0),
        (0.0, 200e-9),
        (-2e-9, 2e-9),
        (-0.008, 0.008),
        (0.002, 0.017),
    )
    return _Corners(*np.array(list(rows)).T.copy())


def _nodes(
    resistors: Resistors, c: _Corners
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Solve KCL directly at REF and OUT for the released and sinking states."""
    rt, rb, rf, ru = resistors
    gt = 1e-3 / (rt * c.rt_scale)
    gb = 1e-3 / (rb * c.rb_scale)
    gf = 1e-3 / (rf * c.rf_scale)
    gu = 1e-3 / (ru * c.ru_scale) if ru else 0.0
    a = gt + gb + gf
    b = gu + gf + 1 / c.rl
    i_ref = gt * c.v - c.ib
    i_out = gu * c.v

    # [ a    -gf ] [ REF ] = [ i_ref ]
    # [ -gf   d  ] [ OUT ]   [ j_out ]
    # Leakage is drawn only in the released state. The sink connects Rd to ground.
    def state(d: np.ndarray, j_out: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        det = a * d - gf * gf
        ref = (d * i_ref + gf * j_out) / det
        out = (gf * i_ref + a * j_out) / det
        return ref, out

    ref_h, high = state(b, i_out - c.off)
    ref_l, low = state(b + 1 / c.rd, i_out)
    return ref_h, high, ref_l, low


def _steps(v: np.ndarray, rise: np.ndarray, fall: np.ndarray) -> bool:
    """Start high at zero. Equality holds the previous state, a back-flip is unstable."""
    high = np.ones(v.shape, dtype=bool)
    for fraction, expected in ((0.2, True), (0.5, True), (0.8, False), (0.5, False), (0.2, True)):
        vin = v * fraction
        high = np.where(high, vin <= rise, vin < fall)
        if not np.all(high == expected):
            return False
        if np.any(vin > rise if expected else vin < fall):
            return False
    return True


class _Assessment(NamedTuple):
    failed: list[str]
    margins: dict[str, float]
    details: dict[str, object]


def _assess(resistors: Resistors, load: Load, c: _Corners) -> _Assessment:
    load_k, limit = load
    ref_h, high, ref_l, low = _nodes(resistors, c)
    rise = ref_h + c.offset + c.hyst / 2
    fall = ref_l + c.offset - c.hyst / 2
    steps_ok = _steps(c.v, rise, fall)

    def span(x: np.ndarray) -> list[float]:
        fraction = x / c.v
        return [float(fraction.min()), float(fraction.max())]

    # Subtract within each sample before reducing. Cross-sample subtraction would
    # combine thresholds from two different physical devices.
    windows = {"rise": span(rise), "fall": span(fall), "width": span(rise - fall)}
    high_min, high_max = span(high)
    low_max = span(low)[1]
    ref_high, ref_low = span(ref_h), span(ref_l)
    ref_min = min(ref_high[0], ref_low[0])
    ref_max = max(ref_high[1], ref_low[1])
    sink_ma = float((low / c.rd).max()) * 1000
    margins = {
        "logic_high": (high_min - 0.70) / 0.30,
        "logic_low": (0.30 - low_max) / 0.30,
        "common_mode": min(ref_min, 1 - ref_max),
        # Failing margins are used only as signs. Avoid overflow for tiny limits.
        "sink": (limit - sink_ma) / limit if sink_ma <= limit else -1.0,
    }
    for name, lower, upper in (("rise", 0.54, 0.59), ("fall", 0.41, 0.46), ("width", 0.10, 0.15)):
        lo, hi = windows[name]
        margins[name] = min(lo - lower, upper - hi) / (upper - lower)
    failed = [gate for gate, margin in margins.items() if margin < 0]
    if not steps_ok:
        failed.append("steps")
    details = {
        "load_k": load_k,
        "limit_ma": limit,
        "corners": int(c.v.size),
        "fractions": {
            "high": [high_min, high_max],
            "low_max": low_max,
            "ref": [ref_min, ref_max],
            **windows,
        },
        "sink_max_ma": sink_ma,
        "steps_ok": steps_ok,
        "failed": failed,
    }
    return _Assessment(failed, margins, details)


def _choices(mode: str, initial: Resistors) -> list[tuple[int, Resistors]]:
    """Sort first by the number of resistor edits, then by the resistor tuple."""
    if mode == "replace":
        return [(0, initial)]
    designs = [(*initial[:3], ru) for ru in PULL_UP] if mode == "pull" else product(*CHOICES)
    return sorted((sum(a != b for a, b in zip(r, initial, strict=True)), r) for r in designs)


def solve_input(q: object) -> dict[str, object]:
    """Return a JSON-compatible decision, using one unit per candidate, load and corner."""
    mode, loads, initial, budget = _parse(q)
    nominal = mode == "nominal"
    tables = {fitted: [_corners(k, fitted, nominal) for k, _ in loads] for fitted in (False, True)}
    work = {"budget": budget, "used": 0, "candidates": 0}
    rejected: Counter[str] = Counter()
    diagnostics: dict[str, object] = {
        "mode": mode,
        "sampling": "nominal" if nominal else "endpoints",
        "rejected_by_gate": rejected,
    }
    result: dict[str, object] = {
        "status": "review",
        "design": None,
        "work": work,
        "diagnostics": diagnostics,
    }
    best: Resistors | None = None
    best_score = -1.0
    best_edits = 0
    selection: dict[str, object] = {}
    for edits, design in _choices(mode, initial):
        if best is not None and edits > best_edits:
            break
        cases = tables[bool(design[3])]
        cost = sum(int(c.v.size) for c in cases)
        if work["used"] + cost > budget:
            # Do not claim optimal slack for a partially searched edit count.
            result["status"] = "budget"
            diagnostics["next_cost"] = cost
            return result
        assessments = [_assess(design, load, c) for load, c in zip(loads, cases, strict=True)]
        work["used"] += cost
        work["candidates"] += 1
        failed = sorted({gate for item in assessments for gate in item.failed})
        if failed and mode != "replace":
            rejected.update(failed)
            continue
        score, index, gate = min(
            (margin, i, name)
            for i, item in enumerate(assessments)
            for name, margin in item.margins.items()
        )
        if best is None or score > best_score:
            best, best_score, best_edits = design, score, edits
            selection = {
                "changed_resistors": edits,
                "predicted_pass": not failed,
                "worst_normalized_slack": score if not failed else None,
                "limiting_gate": gate if not failed else None,
                "limiting_load_index": index if not failed else None,
                "loads": [item.details for item in assessments],
            }
    if best is not None:
        result["status"] = "proposed"
        result["design"] = [TARGET, *best]
        diagnostics.update(selection)
    return result
