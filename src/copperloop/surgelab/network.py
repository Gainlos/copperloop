"""Reduced-order, non-production input stages and sampled qualification conditions."""

from itertools import product

from ..transferlab.contract import need

PARTS = {
    "J1": ("1715721", ["BAT", "GND"]),
    "D2": ("1N4007-E3/54", ["RAW", "BAT"]),
    "Q1": ("IXTH75N10L2", ["GATE", "RAW", "VIN"]),
    "R15": ("PR01000104701JR500", ["RAW", "GATE"]),
    "D3": ("BZX85C56-TAP", ["GATE", "GND"]),
    "D4": ("BZT52C12-7-F", ["GATE", "VIN"]),
    "R16": ("PR01000104701JR500", ["VIN", "GND"]),
    "C5": ("CGA6M2X7R2A105K200AA", ["GATE", "GND"]),
    "C6": ("CGA6N3X7R2A225K230AB", ["VIN", "GND"]),
    "C7": ("CGA6N3X7R2A225K230AB", ["VIN", "GND"]),
}


EXTRA = {"bias14": ("TNPW12061K40BEEA", 1400, 0.001), "bias10": ("RC2010FR-071KL", 1000, 0.01)}


def params(kind, corner):
    src = PARAMETERS[corner]
    if kind not in EXTRA:
        return src
    _, r, t = EXTRA[kind]
    sign = 1 if corner == "early" else -1 if corner in ("late", "light") else 0
    return {**src, "rg": r * (1 + t * sign)}


def circuit(kind):
    if kind in EXTRA:
        g = circuit("clamp")
        g["R15"]["mpn"] = EXTRA[kind][0]
        return g
    need(kind in ("diode", "delay", "clamp", "missing"), "kind")
    skip = {
        "diode": {"D3", "D4", "Q1", "R15", "C5"},
        "delay": {"D3"},
        "clamp": set(),
        "missing": {"D2"},
    }[kind]
    replace = {"diode": {"RAW": "VIN"}, "missing": {"RAW": "BAT"}}.get(kind, {})
    return {
        k: dict(mpn=mp, nets=[replace.get(n, n) for n in nodes])
        for k, (mp, nodes) in PARTS.items()
        if k not in skip
    }


# Pressure combinations, not joint probability distributions.
PARAMETERS = {
    "nominal": dict(
        zener=56.0,
        vth=3.5,
        gm=1.0,
        rg=4700.0,
        bleed=4700.0,
        factor=1.0,
        leak=5.0,
        vf=0.75,
        watts=6.0,
    ),
    "early": dict(
        zener=52.0,
        vth=4.5,
        gm=0.5,
        rg=4935.0,
        bleed=4465.0,
        factor=1.1,
        leak=5.0,
        vf=1.0,
        watts=6.0,
    ),
    "late": dict(
        zener=60.0 * 1.095,
        vth=2.5,
        gm=2.0,
        rg=4465.0,
        bleed=5058.375,
        factor=0.4,
        leak=50.0,
        vf=0.55,
        watts=6.0,
    ),
    "light": dict(
        zener=60.0 * 1.095,
        vth=2.5,
        gm=2.0,
        rg=4465.0,
        bleed=5058.375,
        factor=0.4,
        leak=50.0,
        vf=0.55,
        watts=3.0,
    ),
    "reduced": dict(
        zener=56.0,
        vth=3.5,
        gm=1.0,
        rg=4700.0,
        bleed=4700.0,
        factor=0.4,
        leak=5.0,
        vf=0.75,
        watts=6.0,
    ),
}


def cases():
    envelope = product((1.5, 2.5), (0.05, 0.25), (8, 12), (0.05, 0.25))
    out = [
        ("pulse", kind, corner, r, u, w, d)
        for r, u, w, d in envelope
        for kind in ("diode", "delay", "clamp")
        for corner in ("nominal", "early", "late")
    ]
    for param in ("light", "reduced"):
        out.extend(
            ("pulse", "clamp", param, r, u, w, d)
            for r, u, w, d in product((1.5, 2.5), (0.05, 0.25), (8, 12), (0.05, 0.25))
        )
    out.extend(
        ("reverse", kind, corner, r, u, w, 0)
        for r, u, w in product((1.5, 2.5), (0.05, 1.0), (80, 120))
        for kind in ("clamp", "missing")
        for corner in ("nominal", "late")
    )
    follow = [
        (evt, variant, *rest) for variant in EXTRA for evt, kind, *rest in out if kind == "clamp"
    ]
    return out + follow


def supply(case):
    event, _, _, _, rise, width, fall = case
    if event == "pulse":
        t = 1 + rise + width
        return [(0, 54), (1, 54), (1 + rise, 72), (t, 72), (t + fall, 54), (t + fall + 100, 54)]
    return [(0, 0), (rise, -54), (rise + width, -54)]
