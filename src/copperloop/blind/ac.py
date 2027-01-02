"""Magnitude limits on a saved three-port RC network, with independent nodal replay."""

import math
from itertools import product

import numpy as np

from ..functional import spice
from ..functional.spec import si, tolerance


def corners(bom):
    refs = sorted(bom)
    for signs in [(0,) * len(refs), *product((-1, 1), repeat=len(refs))]:
        key = "nominal" if not signs[0] else "".join("+" if s == 1 else "-" for s in signs)
        yield (
            key,
            {r: si(bom[r]) * (1 + s * tolerance(r)) for r, s in zip(refs, signs, strict=True)},
        )


def predict(family, case, nets, values):
    """Kirchhoff current balance on unknown nodes, voltages relative to GND."""
    known = {"GND": 0, "VIN": case["vin"]}
    if family == "mix":
        known["A"] = case["aux"]
    nodes = sorted({pin for pair in nets.values() for pin in pair} - known.keys())
    y = np.zeros((len(nodes), len(nodes)), complex)
    b = np.zeros(len(nodes), complex)
    for ref, (a, z) in nets.items():
        g = 1 / values[ref] if ref.startswith("R") else 2j * math.pi * case["hz"] * values[ref]
        for p, q in ((a, z), (z, a)):
            if p in known:
                continue
            i = nodes.index(p)
            y[i, i] += g
            if q in known:
                b[i] += g * known[q]
            else:
                y[i, nodes.index(q)] -= g
    for i, n in enumerate(nodes):
        if n in {"OUT", "A"}:
            y[i, i] += 1 / case["load" if n == "OUT" else "aux"]
    volts = known | dict(zip(nodes, np.linalg.solve(y, b), strict=True))
    return {
        "out": float(abs(volts["OUT"])),
        "a": float(abs(volts["A"])),
        "diff": float(abs(volts["OUT"] - volts["A"])),
    }


def _source(node, v):
    return f"V{node} {node} 0 dc 0 ac {abs(v)} {180 if v < 0 else 0}"


def deck(task, nets, bom):
    # Names are generated here. No participant text becomes a SPICE expression.
    lines = ["CopperLoop three port"]
    calls = [".control", "set numdgt=15"]
    queries = {}
    for i, case in enumerate(task["cases"]):
        calls.append(f"ac lin 1 {case['hz']} {case['hz']}")
        for k, (corner, values) in enumerate(corners(bom)):
            suffix = f"_{i}_{k}"
            pin = {n: n.lower() + suffix for n in ("VIN", "OUT", "A", "B")} | {"GND": "0"}
            a, out = pin["A"], pin["OUT"]
            lines.extend(
                [_source(pin["VIN"], case["vin"]), f"Rload{suffix} {out} 0 {case['load']}"]
            )
            if task["family"] == "mix":
                lines.append(_source(a, case["aux"]))
            else:
                lines.append(f"Raux{suffix} {a} 0 {case['aux']}")
            for ref, v in values.items():
                p, q = nets[ref]
                lines.append(f"{ref}{suffix} {pin[p]} {pin[q]} {v:.16g}")
            estimate = predict(task["family"], case, nets, values)
            for signal, (low, high) in sorted(case["checks"].items()):
                expr = {"out": f"v({out})", "a": f"v({a})", "diff": f"v({out})-v({a})"}[signal]
                name = f"cl{len(queries)}"
                calls.extend([f"let {name}=mag({expr})", f"print {name}"])
                queries[name] = (i, corner, signal, low, high, estimate[signal])
    return "\n".join([*lines, *calls, "quit", ".endc", ".end", ""]), queries


def simulate(task, nets, bom, folder):
    text, queries = deck(task, nets, bom)
    (folder / "ac.cir").write_text(text, encoding="ascii")
    log = spice._run("-n", "-b", "ac.cir", folder=folder)
    (folder / "ac.log").write_text(log, encoding="utf8")
    measured = spice.observations(log, queries)
    probes = []
    for name, (i, corner, signal, lo, hi, prediction) in queries.items():
        v = measured[name]
        if not math.isclose(v, prediction, rel_tol=1e-8, abs_tol=1e-9):
            raise spice.SimulatorError("nodal_disagreement")
        margin = min(v - lo, hi - v) / (hi - lo)
        probes.append(
            dict(
                case=i,
                corner=corner,
                signal=signal,
                volts=v,
                low=lo,
                high=hi,
                margin=margin,
                delta=abs(v - prediction),
            )
        )
    return dict(
        passed=all(p["margin"] >= 0 for p in probes),
        worst_margin=min(p["margin"] for p in probes),
        probes=probes,
    )
