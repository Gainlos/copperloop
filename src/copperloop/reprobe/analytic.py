"""One-channel, three-node switched acquisition on the public development fixture.

The batch solves the two intervals by diagonalizing passive impedance matrices.
A scalar Decimal replay stamps node derivatives and exponentiates them directly.
All resistances are in kΩ, capacitances in pF, times in ns and voltages in V.
"""

import math
from decimal import Decimal, localcontext
from itertools import product

import numpy as np

# The transferlab port-v1 inventory. This reader can run without its grader.
GRID = (100, 120, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200, 1500, 1800, 2200)
# Line endpoints, drive resistors, instrument loads, and instrument capacitances.
_FIXTURES = {
    "cc": ((4.845, 5.355), (10.0, 22.0, 56.0), (2000.0, 10000.0), (10.0, 50.0)),
    "pull": ((9.5, 10.5), (0.02, 0.08), (1000.0, 4700.0), (10.0, 40.0)),
}
_RANGES = {
    "wait_ns": (1000, 200000),
    "window_ns": (1000, 200000),
    "gap_ns": (1000, 200000),
    "reads": (1, 2),
    "ron_k": (1, 10),
    "hold_pf": (1, 100),
}
_INPUTS = ("line_k", "driver_k", "series_k", "shunt_k", "load_k", "line_pf", "pad_pf")
_CASE = {*_INPUTS, "kind", "pre", "after", "schedule", "samples"}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _schedule(s):
    _require(type(s) is dict and s.keys() == _RANGES.keys(), "schedule")
    for key, (low, high) in _RANGES.items():
        _require(type(s[key]) is int and low <= s[key] <= high, key)


def _limits(nominal):
    # Compute nominal * 0.99 and * 1.01 without a floating-point intermediate.
    return nominal * 99 / 100, nominal * 101 / 100


def _corners(kind, design):
    _require(type(kind) is str and kind in _FIXTURES, "kind")
    _require(
        type(design) is dict
        and design.keys() == {"series_k", "shunt_k"}
        and all(type(v) is int and v in GRID for v in design.values()),
        "design",
    )
    line, drive, load, pad = _FIXTURES[kind]
    axes = (
        line,
        drive,
        _limits(design["series_k"]),
        _limits(design["shunt_k"]),
        load,
        (10.0, 50.0),
        pad,
    )
    return np.array(list(product(*axes)), dtype=float)


def _propagator(z, caps):
    """Time constants are eigenvalues of sqrt(C) Z sqrt(C).

    Using the passive impedance form retains the slow modes when the closed
    switch and line driver are much stronger than the added shunt.
    """
    scale = np.sqrt(caps)
    tau, u = np.linalg.eigh(z * (scale[:, :, None] * scale[:, None, :]))
    if not (np.isfinite(tau) & (tau > 0)).all():
        raise ArithmeticError("time_constants")
    left = u / scale[:, :, None]
    right = u.transpose(0, 2, 1) * scale[:, None, :]

    def advance(dt, voltage):
        # The last axis contains the two independent precharges.
        with np.errstate(under="ignore"):
            decay = np.exp(-dt / tau)
            return left @ (decay[:, :, None] * (right @ voltage))

    return advance


def _simulate(kind, corners, s):
    """Compute the sampled deviations at both edges, for both precharges."""
    # Rows 2*i, 2*i+1 share all physical components and end high, low.
    line, driver, series, shunt, load, cl, cp = np.repeat(corners, 2, axis=0).T
    high = np.arange(line.size) % 2 == 0
    switched = (high if kind == "cc" else ~high) / driver
    gl = switched + 1 / line
    gp = 1 / load + 1 / shunt
    gs = 1 / series
    source = switched if kind == "cc" else 1 / line

    # Invert the grounded L-P ladder. Current injected at H sees the P
    # impedance and a further Ron. In equilibrium H and P coincide on track.
    det = gl * gp + gs * (gl + gp)
    z = np.empty((line.size, 3, 3))
    z[:, 0, 0] = (gp + gs) / det
    z[:, 0, 1:] = z[:, 1:, 0] = (gs / det)[:, None]
    z[:, 1:, 1:] = ((gl + gs) / det)[:, None, None]
    z[:, 2, 2] += s["ron_k"]
    caps = np.column_stack((cl, cp, np.full_like(cp, s["hold_pf"])))
    off = _propagator(z[:, :2, :2], caps[:, :2])
    on = _propagator(z, caps)

    target = source[:, None] * z[:, :, 0]
    opposite = np.arange(line.size) ^ 1
    initial = target[opposite] - target
    swing = np.abs(initial[:, :2])
    if not (swing > 0).all():
        raise ArithmeticError("missing_swing")

    # Track deviations, not absolute voltages, even when a sample is very
    # close to DC. During open intervals only L and P relax; H keeps its charge.
    delta = np.repeat(initial[:, :, None], 2, axis=2)
    delta[:, 2, :] = [0.0, 1.0] - target[:, 2, None]
    reads = []
    for delay in (s["wait_ns"], s["gap_ns"])[: s["reads"]]:
        delta[:, :2, :] = off(delay, delta[:, :2, :])
        delta = on(s["window_ns"], delta)
        reads.append(delta.copy())
    return target, swing, np.stack(reads)


def assess(kind, design, schedule):
    """Report worst errors for one channel, without setting acceptance limits.

    Error uses H at the last read. Kick is the worst L deviation at a read,
    including a discarded read. It does not bound continuous-time excursions.
    """
    _schedule(schedule)
    corners = _corners(kind, design)
    with np.errstate(divide="raise", invalid="raise", over="raise", under="ignore"):
        target, swing, delta = _simulate(kind, corners, schedule)
        error = np.abs(delta[-1, :, 2, :]) / swing[:, 1, None]
        kick = np.abs(delta[:, :, 0, :]).max(axis=0) / swing[:, 0, None]
    if not all(np.isfinite(values).all() for values in (error, kick, delta)):
        raise ArithmeticError("nonfinite_response")

    def witness(values):
        # First exact maximum in product order, high then low, pre=0 then 1.
        row, pre = divmod(int(values.argmax()), 2)
        sample = target[row] + delta[:, row, :, pre]
        return {
            "kind": kind,
            **dict(zip(_INPUTS, corners[row // 2].tolist(), strict=True)),
            "after": "low" if row % 2 else "high",
            "pre": pre,
            "schedule": schedule.copy(),
            "samples": sample.tolist(),
        }

    return {
        "trials": int(error.size),
        "max_error": float(error.max()),
        "max_kick": float(kick.max()),
        "witnesses": {"error": witness(error), "kick": witness(kick)},
    }


def _valid_case(c):
    _require(type(c) is dict and c.keys() == _CASE, "case_fields")
    _require(type(c["kind"]) is str and c["kind"] in _FIXTURES, "kind")
    _require(type(c["pre"]) is int and c["pre"] in (0, 1), "pre")
    _require(type(c["after"]) is str and c["after"] in ("high", "low"), "after")
    _schedule(c["schedule"])
    line, drive, load, pad = _FIXTURES[c["kind"]]
    resistors = {v for n in GRID for v in _limits(n)}
    sets = (line, drive, resistors, resistors, load, (10.0, 50.0), pad)
    for key, allowed in zip(_INPUTS, sets, strict=True):
        _require(type(c[key]) in (int, float) and c[key] in allowed, key)
    samples = c["samples"]
    _require(
        type(samples) is list
        and len(samples) == c["schedule"]["reads"]
        and all(
            type(row) is list
            and len(row) == 3
            and all(type(v) in (int, float) and 0 <= v <= 1 and math.isfinite(v) for v in row)
            for row in samples
        ),
        "samples",
    )


def _multiply(a, b):
    return [
        [sum(x * y for x, y in zip(row, col, strict=True)) for col in zip(*b, strict=True)]
        for row in a
    ]


def _exp(generator, dt):
    """Decimal 3x3 matrix exponential via scaling, Taylor terms and squaring."""
    identity = [[Decimal(i == j) for j in range(3)] for i in range(3)]
    width = Decimal(dt)
    norm = max(sum(map(abs, row)) for row in generator)
    powers = 0
    while width * norm > Decimal("0.5"):
        width /= 2
        powers += 1
    result = term = identity
    for k in range(1, 100):
        term = [[v * width / k for v in row] for row in _multiply(generator, term)]
        update = [[result[i][j] + term[i][j] for j in range(3)] for i in range(3)]
        if update == result:
            break
        result = update
    else:
        raise ArithmeticError("matrix_exponential")
    for _ in range(powers):
        result = _multiply(result, result)
    return result


def scalar(case):
    """Reconstruct all samples at one endpoint independently of the batch.

    The supplied samples are checked for shape/range only. Equilibria use
    voltage division. The switched network uses node-current equations.
    """
    _valid_case(case)
    with localcontext() as ctx:
        ctx.prec = 52
        rl, rd, rs, rp, load, cl, cp = (Decimal(str(case[k])) for k in _INPUTS)
        s = case["schedule"]
        ch = Decimal(s["hold_pf"])
        cc = case["kind"] == "cc"
        high = case["after"] == "high"
        zero = Decimal(0)
        pad = rp * load / (rp + load)

        def dc(state):
            active = cc == state
            branch = 1 / rd if active else zero
            drive = branch if cc else 1 / rl
            line = drive / (1 / rl + branch + 1 / (rs + pad))
            return line, line * pad / (rs + pad)

        before = dc(not high)
        line, port = dc(high)
        line_g = 1 / rl + (1 / rd if cc == high else zero)
        gs = 1 / rs

        def generator(g):
            return [
                [-(line_g + gs) / cl, gs / cl, zero],
                [gs / cp, -(gs + 1 / pad + g) / cp, g / cp],
                [zero, g / ch, -g / ch],
            ]

        off = generator(zero)
        on = _exp(generator(1 / Decimal(s["ron_k"])), s["window_ns"])
        residual = [[before[0] - line], [before[1] - port], [Decimal(case["pre"]) - port]]
        samples = []
        for gap in (s["wait_ns"], s["gap_ns"])[: s["reads"]]:
            residual = _multiply(on, _multiply(_exp(off, gap), residual))
            samples.append(
                [float(x + row[0]) for x, row in zip((line, port, port), residual, strict=True)]
            )
        return samples
