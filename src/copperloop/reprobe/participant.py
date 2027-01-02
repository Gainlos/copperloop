"""Deterministic search for a replacement sampling probe on one active channel."""

from itertools import product
from math import ceil, log2

import numpy as np

from . import electrical

_TIMING = ("wait_ns", "window_ns", "reads")
_RESISTORS = ("series_k", "shunt_k")
_BOUNDS = {
    "wait_ns": (1000, 200000),
    "window_ns": (1000, 200000),
    "gap_ns": (1000, 200000),
    "reads": (1, 2),
    "ron_k": (1, 10),
    "hold_pf": (1, 100),
}


def _validate(data):
    fields = {
        "kind",
        "channels",
        "active",
        "initial",
        "clocks",
        "max_error",
        "max_kick",
        "mode",
        "budget",
    }
    if type(data) is not dict or set(data) != fields:
        raise ValueError("invalid input fields")
    kind, channels, active = data["kind"], data["channels"], data["active"]
    if type(kind) is not str or kind not in ("pull", "cc"):
        raise ValueError("invalid fixture")
    if type(channels) is not list or len(channels) != (1 if kind == "pull" else 2):
        raise ValueError("wrong channel count")
    for ch in channels:
        if (
            type(ch) is not dict
            or set(ch) != set(_RESISTORS)
            or any(type(v) is not int or v not in electrical.GRID for v in ch.values())
        ):
            raise ValueError("invalid resistor pair")
    if type(active) is not int or not 0 <= active < len(channels):
        raise ValueError("invalid active channel")
    initial, clocks = data["initial"], data["clocks"]
    if type(initial) is not dict or initial.keys() != _BOUNDS.keys():
        raise ValueError("invalid schedule fields")
    if type(clocks) is not list or len(clocks) != 4:
        raise ValueError("expected four clock choices")
    for clock in clocks:
        if type(clock) is not list or len(clock) != len(_TIMING):
            raise ValueError("invalid clock triple")
        schedule = initial | dict(zip(_TIMING, clock, strict=True))
        for key, (lo, hi) in _BOUNDS.items():
            if type(schedule[key]) is not int or not lo <= schedule[key] <= hi:
                raise ValueError("invalid schedule value")
    start = [initial[k] for k in _TIMING]
    if any(type(x) is not int for x in start) or start not in clocks:
        raise ValueError("missing or invalid initial clock")
    for key in ("max_error", "max_kick"):
        if type(data[key]) not in (float, int) or not 0 < data[key] < float("inf"):
            raise ValueError("invalid limit")
    if type(data["mode"]) is not str or data["mode"] not in (
        "keep",
        "timing",
        "resistors",
        "joint",
        "fixed",
        "guarded",
    ):
        raise ValueError("unknown search mode")
    if type(data["budget"]) is not int or data["budget"] < 0:
        raise ValueError("invalid budget")


def _corners(line, drivers, loads, pad_caps):
    # One row per loaded combination and destination. Two RHS columns handle precharge.
    return np.array(
        list(
            product(
                (0.95 * line, 1.05 * line),
                drivers,
                (0.99, 1.01),
                (0.99, 1.01),
                loads,
                (10, 50),
                pad_caps,
                (0, 1),
            )
        ),
        dtype=float,
    ).T


_CORNERS = {
    "cc": _corners(5.1, (10, 22, 56), (2000, 10000), (10, 50)),
    "pull": _corners(10, (0.02, 0.08), (1000, 4700), (10, 40)),
}


def _flow(generator, duration):
    """Exponential by a Taylor polynomial on a short interval, then repeated squaring."""
    matrix = generator * duration
    norm = np.abs(matrix).sum(axis=2).max()
    squares = max(0, ceil(log2(2 * norm)))
    step = matrix / (2**squares)
    # ||step||_inf <= 1/2. Degree 15 gives a truncation bound below 1.3e-18 here.
    identity = np.eye(3)
    flow = identity
    for degree in range(15, 0, -1):
        flow = identity + (step @ flow) / degree
    for _ in range(squares):
        flow = flow @ flow
    return flow


def _predict(kind, design, schedule):
    """Maxima on the active channel, with voltages relative to final equilibrium."""
    line, driver, ts, tp, load, cl, cp, high = _CORNERS[kind]
    gs = 1 / (ts * design["series_k"])
    gp = 1 / (tp * design["shunt_k"]) + 1 / load
    ratio = gs / (gs + gp)
    base = 1 / line + gp * ratio
    if kind == "cc":
        low_v = np.zeros_like(line)
        high_v = 1 / (1 + driver * base)
        gd = high / driver
    else:
        low_v = (1 / line) / (base + 1 / driver)
        high_v = (1 / line) / base
        gd = (1 - high) / driver

    swing = high_v - low_v
    pad_swing = ratio * swing
    # The switch does not change the equilibrium of L,P. A floating H keeps its
    # last deviation relative to the destination pad equilibrium during a gap.
    state = np.empty((len(line), 3, 2))
    state[:, 0] = ((1 - 2 * high) * swing)[:, None]
    state[:, 1] = ((1 - 2 * high) * pad_swing)[:, None]
    state[:, 2] = np.array([0, 1]) - (ratio * (low_v + high * swing))[:, None]

    # dV/dt = A V, with kOhm pF = ns. Open switch has a zero H row and column.
    opened = np.zeros((len(line), 3, 3))
    opened[:, 0, 0] = -(1 / line + gd + gs) / cl
    opened[:, 0, 1] = gs / cl
    opened[:, 1, 0] = gs / cp
    opened[:, 1, 1] = -(gs + gp) / cp
    closed = opened.copy()
    switch = 1 / schedule["ron_k"]
    closed[:, 1, 1] -= switch / cp
    closed[:, 1, 2] = switch / cp
    closed[:, 2, 1] = switch / schedule["hold_pf"]
    closed[:, 2, 2] = -closed[:, 2, 1]

    # Fast transients can decay below the smallest representable voltage.
    with np.errstate(under="ignore"):
        window = _flow(closed, schedule["window_ns"])
        state = window @ (_flow(opened, schedule["wait_ns"]) @ state)
        kick = np.abs(state[:, 0])
        if schedule["reads"] == 2:
            state = window @ (_flow(opened, schedule["gap_ns"]) @ state)
            kick = np.maximum(kick, np.abs(state[:, 0]))
        error = np.max(np.abs(state[:, 2]) / pad_swing[:, None])
        kick = np.max(kick / swing[:, None])
    if not np.isfinite([error, kick]).all():
        raise ArithmeticError("nonfinite prediction")
    return float(error), float(kick)


def solve_input(data):
    """Rank by part edits, clock edit, normalized worst loss, then component values."""
    _validate(data)
    kind, mode = data["kind"], data["mode"]
    active = data["active"]
    initial = data["initial"]
    original = tuple(data["channels"][active][k] for k in _RESISTORS)
    start = tuple(initial[k] for k in _TIMING)

    def count_edits(pair):
        return (pair[0] != original[0]) + (pair[1] != original[1])

    pairs = [original]
    clocks = [start]
    if mode in ("resistors", "joint"):
        pairs = sorted(product(electrical.GRID, repeat=2), key=count_edits)
    if mode in ("timing", "joint"):
        clocks.extend(sorted(set(map(tuple, data["clocks"])) - {start}))

    if mode in ("fixed", "guarded"):
        preset = (220, 560) if kind == "pull" else (180, 820)
        pairs = ([original] if mode == "guarded" else []) + [preset]
        fast = tuple(data["clocks"][0])
        clocks = ([start] if mode == "guarded" and start != fast else []) + [fast]
    work = dict(budget=data["budget"], used=0, screens=0, trials=0)

    def charge(key, amount):
        if work["used"] + amount > work["budget"]:
            return False
        work[key] += amount
        work["used"] += amount
        return True

    def empty(status):
        return dict(status=status, channels=None, schedule=None, work=work)

    best = None
    for pair in pairs:
        edits = count_edits(pair)
        if best is not None and edits > best[0][0]:
            break
        channels = [ch.copy() for ch in data["channels"]]
        channels[active] = dict(zip(_RESISTORS, pair, strict=True))
        if not charge("screens", 1):
            return empty("budget")
        old = electrical.evaluate(kind, channels)["status"]
        if old != "passed" and mode not in ("keep", "fixed"):
            continue

        for clock in clocks:
            change = clock != start
            if best is not None and (edits, change) > best[0][:2]:
                continue
            schedule = initial | dict(zip(_TIMING, clock, strict=True))
            if not charge("trials", 2 * _CORNERS[kind].shape[1]):
                return empty("budget")
            error, kick = _predict(kind, channels[active], schedule)
            loss = max(error / data["max_error"], kick / data["max_kick"])
            if mode not in ("keep", "fixed") and loss > 1:
                continue
            key = (edits, change, loss, pair, clock)
            if best is None or key < best[0]:
                diagnostics = dict(old=old, max_error=error, max_kick=kick, slack=1 - loss)
                best = key, channels, schedule, diagnostics

    if best is None:
        return empty("review")
    _, channels, schedule, diagnostics = best
    return dict(
        status="proposed", channels=channels, schedule=schedule, work=work, diagnostics=diagnostics
    )
