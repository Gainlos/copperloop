"""One-shot resistor selection for the public development fixtures.

All voltages use a unit supply. Resistance, capacitance and time use kΩ, pF
and ns. This is a conservative participant estimate without simulator access.
"""

import math
from dataclasses import dataclass
from itertools import product

_LINE_PF = (10, 50)
_TOLERANCES = ((0.95, 1.05), (0.99, 1.01), (0.99, 1.01))
_STEPS = 16


@dataclass(frozen=True)
class _Fixture:
    old_k: float
    drivers_k: tuple
    loads_k: tuple
    port_pf: tuple
    high: tuple
    swing: float
    normal: float
    short: float
    deadline_ns: int


def _parallel(a, b):
    return a * b / (a + b)


def _states(kind, old, driver):
    """Open-circuit voltage and Thevenin resistance for high, then low."""
    active = _parallel(old, driver)
    if kind == "cc":
        return (old / (old + driver), active), (0.0, old)
    return (1.0, old), (driver / (driver + old), active)


def _bounds(source, series, tail, line_pf, port_pf, deadline):
    """Upper bounds on residual step fractions at the two public deadlines.

    Normalising each node by its own steady-state change gives
        x' = -a (x - q y),  y' = -b (y - x),  x(0)=y(0)=1.
    This positive system has nonpositive initial derivatives, so its derivatives
    remain nonpositive. During a subinterval, holding y at its left upper bound
    bounds x from above. Convolving this bound into y preserves the upper bound.
    """
    a = (1 / source + 1 / series) / line_pf
    b = (1 / series + 1 / tail) / port_pf
    q = (source / (source + series)) * (tail / (series + tail))
    line_limit = 1.25 * math.log(10) * source * line_pf
    line_upper = q + (1 - q) * math.exp(-a * line_limit)
    dt = deadline / _STEPS
    u, w = math.exp(-a * dt), math.exp(-b * dt)
    # Integral of b exp(-b(dt-t)) exp(-a t). The limit handles a == b.
    gap = abs(a - b)
    link = b * max(u, w) * (-math.expm1(-gap * dt) / gap if gap else dt)
    x, y = 1.0, 1.0
    for _ in range(_STEPS):
        x, y = u * x + q * (1 - u) * y, link * x + (w + q * (1 - w - link)) * y
    return line_upper, y


def _estimate(kind, series_k, shunt_k, spec):
    low_high, high_high = math.inf, 0.0
    low_ratio = normal = open_loss = short = 0.0
    swing = math.inf
    cases = []
    for driver, load, pm, sm, tm in product(spec.drivers_k, spec.loads_k, *_TOLERANCES):
        series, shunt = series_k * sm, shunt_k * tm
        tail = _parallel(shunt, load)
        (vh, rh), (vl, rl) = _states(kind, spec.old_k * pm, driver)
        # Bound loading by source impedance even for a floating CC at zero volts.
        r = max(rh, rl)
        normal = max(normal, r / (r + series + tail))
        open_loss = max(open_loss, r / (r + series + shunt))
        short = max(short, r / (r + series))
        high = tail / (rh + series + tail)
        low = vl * tail / (rl + series + tail)
        low_high = min(low_high, high)
        high_high = max(high_high, high)
        low_ratio = max(low_ratio, low / vh)
        swing = min(swing, vh * high - low)
        cases.extend([(rh, series, tail), (rl, series, tail)])

    midpoint = sum(spec.high) / 2
    half_width = (spec.high[1] - spec.high[0]) / 2
    usage = dict(
        normal_load=normal / spec.normal,
        open_load=open_loss / spec.normal,
        short_load=short / spec.short,
        high_band=max(midpoint - low_high, high_high - midpoint) / half_width,
        low_level=low_ratio / 0.01,
        separation=spec.swing / swing if swing > 0 else math.inf,
    )
    if kind == "cc":
        usage["high_spread"] = (high_high - low_high) / 0.09
    if max(usage.values()) > 1:
        return usage

    line_upper = port_upper = 0.0
    for (source, series, tail), line_pf, port_pf in product(cases, _LINE_PF, spec.port_pf):
        line, port = _bounds(source, series, tail, line_pf, port_pf, spec.deadline_ns)
        line_upper = max(line_upper, line)
        port_upper = max(port_upper, port)
    usage.update(line_residual=line_upper / 0.10, port_residual=port_upper / 0.05)
    return usage


def _positive(value):
    return type(value) in (int, float) and 0 < value <= 1e9


def choose(kind: str, spec: dict, grid: list[int]) -> tuple[dict | None, int]:
    """Minimize worst constraint usage, then sum, then nominal values. At most 289 pairs."""
    if kind not in ("cc", "pull") or type(spec) is not dict or type(grid) is not list:
        raise ValueError("invalid_fixture")
    if not 1 <= len(grid) <= 17 or not all(type(v) is int and _positive(v) for v in grid):
        raise ValueError("invalid_grid")
    fixture = _Fixture(**spec)
    arrays = ("drivers_k", "loads_k", "port_pf", "high")
    if not all(
        type(spec[key]) is list and 1 <= len(spec[key]) <= 3 and all(map(_positive, spec[key]))
        for key in arrays
    ) or not all(_positive(v) for key, v in spec.items() if key not in arrays):
        raise ValueError("invalid_fixture")
    if len(fixture.high) != 2 or fixture.high[0] >= fixture.high[1]:
        raise ValueError("invalid_band")
    best = None
    for series, shunt in product(grid, repeat=2):
        usage = _estimate(kind, series, shunt, fixture)
        rank = (max(usage.values()), sum(usage.values()), series, shunt)
        if rank[0] <= 1 and (best is None or rank < best):
            best = rank
    selected = None if best is None else dict(series_k=best[2], shunt_k=best[3])
    return selected, len(grid) ** 2
