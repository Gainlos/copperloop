"""Nonlinear, local LED branch bench. All stocks and performance targets are synthetic."""

import math
from itertools import product

from ..functional import spice
from ..functional.spec import Check, si

LOT = 200
RESISTORS = [
    "220R",
    "470R",
    "560R",
    "620R",
    "680R",
    "750R",
    "820R",
    "910R",
    "1k",
    "1.1k",
    "1.2k",
    "1.3k",
    "1.5k",
    "1.6k",
    "1.8k",
    "2k",
    "2.2k",
    "2.4k",
    "2.7k",
    "3.3k",
    "4.7k",
]
LEDS = {
    "RED": dict(is_a=1.5e-19, stock=1000, cents=5),
    "AMBER": dict(is_a=3e-21, stock=800, cents=6),
    "GREEN": dict(is_a=2e-24, stock=500, cents=7),
    "RED-TRAY": dict(is_a=1.5e-19, stock=100, cents=4),
}
VT = 8.617333262e-5 * 300.15
N = 2
RS = 12
LIMIT = 0.035
TOLERANCE = 1e-7


def constraints(order):
    return dict(
        on_min_a=0.0012,
        on_max_a=0.0022,
        off_max_a=1e-6,
        off_v=0.3,
        fault_max_a=0.0046 if order.volts == 3.3 else 0.0034,
        resistor_max_w=LIMIT,
        rail_fraction=0.05,
        resistance_fraction=0.01,
        saturation_factors=[0.5, 2],
        temperature_c=27,
        n=N,
        series_ohm=RS,
        lot=LOT,
        resistor_cents=1,
        resistor_stock=1000,
        leds=LEDS,
        resistor_ohms={r: si(r) for r in RESISTORS},
    )


def cases(order, led, resistor):
    spec = constraints(order)
    nominal = si(resistor)
    for phase in ("on", "off", "short"):
        v = spec["off_v"] if phase == "off" else order.volts
        high = (
            spec["on_max_a"]
            if phase == "on"
            else spec["off_max_a"]
            if phase == "off"
            else spec["fault_max_a"]
        )
        low = spec["on_min_a"] if phase == "on" else 0
        corners = product(
            (1,) if phase == "off" else (0.95, 1.05),
            (0.99, 1.01),
            (1,) if phase == "short" else (0.5, 2),
        )
        for i, (x, y, z) in enumerate([(1, 1, 1), *corners]):
            yield (
                phase,
                str(i),
                v * x,
                nominal * y,
                LEDS[led]["is_a"] * z,
                Check("isupply", 100, low, high),
            )


def predict(phase, vin, resistance, saturation, reverse):
    if phase == "short":
        return vin / resistance
    if reverse:
        return saturation * (-math.expm1(-vin / (N * VT)))
    lo, hi = 0.0, vin / resistance
    for _ in range(54):
        current = (lo + hi) / 2
        drop = N * VT * math.log1p(current / saturation) + current * (RS + resistance)
        if drop > vin:
            hi = current
        else:
            lo = current
    return (lo + hi) / 2


def deck(order, led, resistor, reverse):
    lines = [
        "CopperLoop indicator",
        ".temp 27",
        ".options tnom=27 gmin=1e-15 reltol=1e-8 abstol=1e-14 vntol=1e-10",
    ]
    probes = {}
    for i, (phase, label, vin, r, sat, check) in enumerate(cases(order, led, resistor)):
        source = f"Vsrc{i}"
        lines.append(f"{source} v{i} 0 {vin:.12g}")
        if phase == "short":
            lines.append(f"R{i} v{i} 0 {r:.12g}")
        else:
            lines.append(f"R{i} v{i} led{i} {r:.12g}")
            pair = f"0 led{i}" if reverse else f"led{i} 0"
            lines.extend([f".model mdl{i} D(Is={sat:.12g} N={N} Rs={RS})", f"D{i} {pair} mdl{i}"])
        name = f"cl{i}"
        lines.append(f".measure tran {name} FIND i({source}) AT=100u")
        probes[name] = (phase, label, check)
    return "\n".join(lines + [".tran 1u 120u", ".end", ""]), probes


def interpret(order, led, resistor, reverse, observations=None):
    results = []
    scores = {
        "on": True,
        "off": True,
        "short": True,
        "rating": True,
        "stock": LEDS[led]["stock"] >= LOT,
        "polarity": not reverse,
    }
    min_margin = math.inf
    worst_error = 0
    comparison = True
    tests = list(cases(order, led, resistor))
    if observations is not None and len(observations) != len(tests):
        raise ValueError("Missing current measurements")
    for i, (phase, label, vin, r, sat, c) in enumerate(tests):
        predicted = predict(phase, vin, r, sat, reverse)
        v = predicted if observations is None else observations[i]
        if type(v) not in (int, float) or not math.isfinite(v):
            raise ValueError("Invalid current")
        margin = min(v - c.low, c.high - v) / (c.high - c.low)
        if phase == "on":
            min_margin = min(min_margin, margin)
        scores[phase] &= margin >= 0
        scores["rating"] &= v * v * r <= LIMIT
        worst_error = max(worst_error, abs(v - predicted))
        comparison &= (c.low <= predicted <= c.high) == (margin >= 0) and (v * v * r <= LIMIT) == (
            predicted * predicted * r <= LIMIT
        )
        results.append(
            dict(
                phase=phase,
                corner=label,
                volts=vin,
                ohms=r,
                saturation_a=sat,
                low_a=c.low,
                high_a=c.high,
                current_a=v,
                power_w=v * v * r,
            )
        )
    return dict(
        gates=scores,
        on_margin=min_margin,
        unit_cents=1 + LEDS[led]["cents"],
        max_error_a=worst_error,
        agreement=comparison and worst_error <= TOLERANCE,
        measurements=results,
    )


def simulate(order, led, resistor, reverse, out):
    text, probes = deck(order, led, resistor, reverse)
    (out / "branch.cir").write_text(text, encoding="ascii")
    log = spice._run("-n", "-b", "branch.cir", folder=out)
    (out / "branch.log").write_text(log, encoding="utf8")
    values = [v for *_, v in spice.measurements(log, probes)]
    return interpret(order, led, resistor, reverse, values)


def select(order):
    results = []
    for led, resistor in product(LEDS, RESISTORS):
        r = interpret(order, led, resistor, False)
        if all(r["gates"].values()):
            results.append((r["unit_cents"], -r["on_margin"], led, resistor))
    return sorted(results)
