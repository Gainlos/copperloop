"""Simulate only devices verified on a saved PCB. Each event includes every tolerance case."""

import math
from collections import defaultdict

from ..functional import spice
from ..functional.spec import si
from .model import predict
from .spec import EVENTS, SOURCE, corners

ERROR = {"isupply": 5e-7, "vout": 5e-4, "vaux": 5e-4}


def deck(event, devices):
    s = event
    lines = [
        "CopperLoop coupled supply",
        ".options tnom=27 reltol=1e-8 abstol=1e-13 vntol=1e-11 numdgt=12",
    ]
    probes = {}
    for idx, (label, factors) in enumerate(corners()):
        tags = {k: f"n{k}{idx}" for k in ("VIN", "A", "OUT", "B")}
        tags["GND"] = "0"
        src = f"Vsrc{idx}"
        vin, a, b = tags["VIN"], tags["OUT"], tags["B"]
        lines.append(f"{src} supply{idx} 0 {spice._pulse(s.start, s.level, s.width_us)}")
        lines.append(f"Rcable{idx} supply{idx} {vin} {SOURCE}")
        for ref, (value, u, v) in sorted(devices.items()):
            lines.append(f"{ref}_{idx} {tags[u]} {tags[v]} {si(value) * factors[ref]:.14g}")
        for role, node, load, sink in (
            ("old", a, s.sensor_ohm, s.sensor_a),
            ("aux", b, s.aux_ohm, s.aux_a),
        ):
            lines.append(f"R{role}{idx} {node} 0 {load}")
            if sink:
                lines.append(f"I{role}{idx} {node} 0 {spice._pulse(0, sink, s.width_us)}")
        for c in s.checks:
            name = f"cl{len(probes)}"
            signal = {"vout": f"v({a})", "vaux": f"v({b})", "isupply": f"i({src})"}[c.signal]
            lines.append(f".measure tran {name} FIND {signal} AT={c.us + spice.T0}u")
            probes[name] = (s.key, label, c)
    end = max(c.us for c in s.checks) + spice.T0 + 10
    lines.extend([f".tran 0.5u {end}u 0 0.5u", ".end", ""])
    return "\n".join(lines), probes


def measure(folder, devices, *, replay=False):
    values = []
    for e in EVENTS:
        circuit, probes = deck(e, devices)
        path = folder / (e.key + ".cir")
        log = folder / (e.key + ".log")
        if replay:
            if path.read_bytes() != circuit.encode():
                raise ValueError("Unexpected simulated device")
        else:
            path.write_text(circuit, encoding="ascii")
            log.write_text(spice._run("-n", "-b", path.name, folder=folder), encoding="utf8")
        values.extend(v for *_, v in spice.measurements(log.read_text(encoding="utf8"), probes))
    return values


def category(scene, check):
    if scene.key in ("near_short", "accessory_fault"):
        return scene.key
    if scene.key == "startup":
        return "startup"
    return "existing" if check.signal == "vout" else "addition"


def score(tap, bom, values):
    observations = iter(values)
    estimates = predict(tap, bom)
    maxima = defaultdict(float)
    limit = {}
    issues = []
    failed = 0
    nominal = True
    for e in EVENTS:
        for corner, _ in corners():
            for check in e.checks:
                key = category(e, check)
                v = next(observations, None)
                if type(v) not in (int, float) or not math.isfinite(v):
                    raise ValueError("Invalid observation")
                sim = estimates.pop((e.key, corner, check))
                delta = abs(v - sim)
                maxima[check.signal] = max(maxima[check.signal], delta)
                passed = check.low <= v <= check.high
                margin = min(check.high - v, v - check.low) / (check.high - check.low)
                failed += not passed
                nominal &= passed or corner != "nominal"
                point = dict(
                    event=e.key,
                    corner=corner,
                    signal=check.signal,
                    us=check.us,
                    low=check.low,
                    high=check.high,
                    measured=v,
                    margin=margin,
                )
                if key not in limit or limit[key]["margin"] > margin:
                    limit[key] = point
                if delta > ERROR[check.signal] or (check.low <= sim <= check.high) != passed:
                    issues.append(dict(**point, predicted=sim))
    if estimates or list(observations):
        raise ValueError("Extra observations")
    return dict(
        gates={k: v["margin"] >= 0 for k, v in limit.items()},
        nominal=nominal,
        limiting=limit,
        failed_points=failed,
        probes=len(values),
        worst_margin=min(x["margin"] for x in limit.values()),
        disagreements=issues,
        max_error=dict(maxima),
    )
