"""Separate fine-step check of minimum voltage, outside the acceptance gates."""

import math
import re
from dataclasses import replace

import numpy as np

from ..design import bench, network
from ..functional import spice
from ..functional.spec import corners, voltage
from .brief import COMBINED

POINTS = 10001
MEASURE = re.compile(rf"^(cm\d+)\s*=\s*({spice.NUMBER})\s+at=\s*({spice.NUMBER})\s*$", re.ASCII)


def deck(task):
    single = replace(task, scenarios=(COMBINED,))
    text, _ = bench.deck(single)
    controls = []
    labels = []
    for i, (key, _) in enumerate(corners(task), 1):
        labels.append(key)
        controls.append(f".measure tran cm{i} MIN v(out{i}) FROM=100u TO=1100u")
    lines = [
        line for line in text.splitlines() if not line.startswith((".measure", ".tran", ".end"))
    ]
    return "\n".join(lines + controls + [".tran 0.05u 1110u 0 0.05u", ".end", ""]), labels


def parse(log, labels):
    if re.search(
        r"(?im)^\s*(?:error|fatal|warning)\b|simulation interrupted|timestep too small|aborted", log
    ):
        raise spice.SimulatorError("window_simulator_diagnostic")
    found = {}
    for line in log.splitlines():
        if not line.lstrip().startswith("cm"):
            continue
        m = MEASURE.fullmatch(line.strip())
        if not m or m[1] in found:
            raise spice.SimulatorError("window_format")
        value, at = float(m[2]), float(m[3])
        if not math.isfinite(value) or not 0.0001 <= at <= 0.0011:
            raise spice.SimulatorError("window_value")
        found[m[1]] = dict(volts=value, us=round(at * 1e6 - spice.T0, 6))
    if set(found) != {f"cm{i}" for i in range(1, len(labels) + 1)}:
        raise spice.SimulatorError("window_coverage")
    return {label: found[f"cm{i}"] for i, label in enumerate(labels, 1)}


def run(task, out):
    out.mkdir(parents=True, exist_ok=False)
    text, labels = deck(task)
    (out / "window.cir").write_text(text, encoding="ascii")
    log = spice._run("-n", "-b", "window.cir", folder=out)
    (out / "window.log").write_text(log, encoding="utf8")
    return parse(log, labels)


def audit(task, observations, public_minima):
    sweep = replace(COMBINED, checks=tuple(voltage(i / 10, 4.75, 5) for i in range(POINTS)))
    circuit = replace(task, scenarios=(sweep,))
    values = np.stack([v[0] for _, _, v in network.predict(circuit, [circuit.initial])])
    labels = [label for label, _ in corners(circuit)]
    if list(observations) != labels or not np.isfinite(values).all():
        raise ValueError("sweep_coverage")
    result = []
    for i, key in enumerate(labels):
        j = int(np.argmin(values[:, i]))
        predicted = float(values[j, i])
        measured = observations[key]
        if not (math.isfinite(measured["volts"]) and 0 <= measured["us"] <= 1000):
            raise ValueError("invalid_sweep")
        result.append(
            dict(
                corner=key,
                measured=measured["volts"],
                at_us=measured["us"],
                predicted=round(predicted, 10),
                predicted_us=j / 10,
                gap=round(public_minima[key] - measured["volts"], 9),
                error=round(abs(predicted - measured["volts"]), 10),
            )
        )
    return result
