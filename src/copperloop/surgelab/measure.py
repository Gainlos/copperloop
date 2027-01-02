"""Sample-domain audits that ignore all simulator-side success labels."""

import gzip

import numpy as np

from ..blind.workorder import digest
from ..transferlab.contract import need
from . import deck
from . import network as n


def read(raw, case):
    head, body = raw.split(b"\n", 1)
    need(head.decode().split() == deck.COLUMNS, "columns")
    x = np.fromstring(body, sep=" ").reshape((-1, len(deck.COLUMNS)))
    need(x.shape[0] == body.count(b"\n") and np.isfinite(x).all(), "rows")
    t = x[:, 0]
    points = n.supply(case)
    times, volts = zip(*points, strict=True)
    duration = np.array(times) * 0.001
    step = np.diff(t)
    need(
        t[0] == 0 and abs(t[-1] - duration[-1]) < 1e-9 and 0 < min(step) <= max(step) < 1.00001e-5,
        "time",
    )
    need(np.max(abs(np.interp(t, duration, volts) - x[:, 1])) < 1e-5, "stimulus")
    return x.T


def rv(v):
    return round(float(v), 9)


def analyze(x, case):
    t, src, bat, raw, gate, vin, bus, fet, zener, inlet, load, gs = x
    pulse, kind, corner, rh, rise, width, fall = case
    p = n.params(kind, corner)
    switch = kind != "diode"
    u = gate - vin
    d = raw - vin
    # Reconstruct drain conduction separately from Miller and output charging.
    if switch:
        channel = np.minimum(
            np.clip((u - p["vth"]) * p["gm"], 0, None), np.maximum(d / 0.021, 0)
        ) + np.minimum((0.6 + d) * 10, 0)
        bias = (raw - gate) / p["rg"]
    else:
        channel = d * 1000
        bias = gate * 0
    need(np.max(abs(src - bat - inlet * rh)) < 1e-6 and np.max(abs(inlet + bus)) < 1e-7, "source")
    need(np.max(abs(inlet - bias - fet)) < 1e-6, "drain")
    watts = p["watts"] if pulse == "pulse" else 0
    need(np.max(abs(load - vin.clip(0) * watts / np.maximum(vin**2, 400))) < 1e-6, "power")
    # Guard against skipped or inverted device currents in the transient archive.
    ref = (
        np.maximum(0, (gate - p["zener"]) / 120 + 0.004) + np.minimum((gate + 0.6) * 10, 0)
        if kind not in ("diode", "delay")
        else gate * 0
    )
    need(np.max(abs(ref - zener)) < 1e-7, "clamp")
    pair = np.maximum(0, (u - 11.9) / 20) + np.minimum((u + 0.6) * 10, 0) if switch else u * 0
    need(np.max(abs(gs - pair)) < 1e-7, "gate")
    # Power at the terminals of the rectifier includes its 15 pF capacitance.
    terms = dict(
        harness=rh * inlet**2,
        inlet=(bat - raw) * inlet,
        pass_device=d * channel,
        bias=(raw - gate) * bias,
        bleed=vin * vin / p["bleed"],
        clamp=gate * zener,
        gs=u * gs,
        load=vin * load,
    )
    stored = 0.5 * 4.4e-6 * p["factor"] * vin**2
    if switch:
        stored += 0.5 * (
            1e-6 * p["factor"] * gate**2
            + 350e-12 * (raw - gate) ** 2
            + 7750e-12 * u**2
            + 930e-12 * d**2
        )
    else:
        terms["bias"] += gate**2 / 1e6

    # Use all times including long recovery so that a resting final state
    # cannot hide a transient energy mismatch.
    def integral(y):
        return np.cumsum(0.5 * (y[1:] + y[:-1]) * np.diff(t))

    residual = integral(src * inlet - sum(terms.values())) - (stored[1:] - stored[0])
    window = (
        (t <= ((1 + rise + width + fall) * 0.001 + 1e-12)) & (t >= 0.001 - 1e-12)
        if pulse == "pulse"
        else t >= 0
    )
    current = abs(bus)
    peak = int(np.argmax(vin))
    post = t >= ((rise + 10) * 0.001 if pulse == "reverse" else (1 + rise + width + fall) * 0.001)
    bound = np.max(abs(residual)) * 1e6
    info = dict(
        maximum=rv(vin.max()),
        minimum=rv(vin.min()),
        peak_ms=rv(t[peak] * 1e3),
        baseline=rv(vin[0]),
        final=rv(vin[-1]),
        recovery=rv(abs(vin[-1] - vin[0])),
        late_ma=rv(current[post].max() * 1e3),
        late_min=rv(vin[post].min()),
        late_max=rv(vin[post].max()),
        inlet_peak=rv(current.max()),
        clamp_ma=rv(1e3 * zener.max()),
        power_peak={k: rv(v.max()) for k, v in terms.items()},
        energy_mj={k: rv(np.trapezoid(v[window], t[window]) * 1e3) for k, v in terms.items()},
        residual_uj=rv(bound),
    )
    if switch:
        info.update(vds=rv(abs(d).max()), vgs=rv(abs(u).max()), amps=rv(abs(channel).max()))
    # Retain every peak, every input knot, and the two sides of the 10 ms check.
    keys = [
        0,
        len(t) - 1,
        peak,
        np.argmin(vin),
        np.argmax(abs(channel)),
        np.argmax(abs(u)),
        np.argmax(abs(d)),
        np.argmax(current),
        np.argmax(zener),
        np.argmax(terms["pass_device"]),
        np.argmax(terms["gs"]),
        np.argmax(abs(residual)) + 1,
    ]
    if pulse == "pulse":
        stop = (1 + rise + width) * 0.001
        held = np.flatnonzero((t >= stop - 0.00025 - 1e-12) & (t <= stop + 1e-12))
        need(len(held) >= 24 and abs(t[held[-1]] - stop) < 1e-8, "plateau")
        values = zener[held] * 1e3
        info.update(plateau=[rv(values.min()), rv(values.max())])
        keys.extend([held[values.argmin()], held[values.argmax()]])
    for value in (current, vin, -vin):
        keys.append(np.where(post)[0][value[post].argmax()])
    keys.extend(v.argmax() for v in terms.values())
    edges = [int(np.searchsorted(t, a * 0.001)) for a, _ in n.supply(case)]
    edges += [int(np.argmax(post))]
    keys += [i + j for i in edges for j in (-1, 0, 1) if 0 <= i + j < len(t)]
    # Dense, deterministic excerpts for post-hoc diagnostics.
    keys.extend(np.linspace(0, len(t) - 1, 161, dtype=int))
    return info, [[int(i), *[rv(y) for y in x[:, i]]] for i in sorted(set(keys))]


def collect(folder, catalog, extension=None):
    cases = []
    for k, case in enumerate(n.cases()):
        path = (extension if extension is not None and k >= 208 else folder) / f"{k:03d}.gz"
        need(
            path.is_file() and not path.is_symlink() and path.stat().st_size < 10_000_000, "packet"
        )
        raw = gzip.decompress(path.read_bytes())
        x = read(raw, case)
        measures, trace = analyze(x, case)
        cases.append(
            dict(
                case=case,
                deck=digest(deck.build(case, catalog["graphs"][case[1]])),
                hash=digest(raw),
                points=len(x[0]),
                metrics=measures,
                trace=trace,
            )
        )
    return cases
