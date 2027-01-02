"""Full node equations over the complete tolerance product and solver readback."""

import csv
import io
from collections import Counter
from itertools import product

import numpy as np

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import fixture as f
from . import model, spice

SIGNS = np.array(list(product([0.99, 1.01], repeat=7))).T[:, :, None]
SUPPLY = np.array([11.4, 12.6, 11.4, 12.6])[:, None, None]
LOGIC = np.array([4.75, 4.75, 5.25, 5.25])[:, None, None]
NETWORK = np.array([950, 1050, 4465, 4935, np.inf, 0, 10, 100], dtype=float)
EXTERNAL = np.array([0, 0, 0, 0, 0, 0, 0, 12], dtype=float)


def catalogue(visible):
    def items(section):
        records = list(csv.DictReader(io.StringIO(visible["parts/" + section + ".csv"].decode())))
        return {row["mpn"]: row for row in records}

    stock = items("resistors_shunts")
    ic = items("ics_analog_signal")["LM393BDR"]
    need(
        parse(ic["pin_map"])
        == {
            str(i + 1): name
            for i, name in enumerate(("OUTA", "INA-", "INA+", "VSS", "INB+", "INB-", "OUTB", "VDD"))
        },
        "pin map",
    )
    records = {}
    for value, part in f.PARTS.items():
        row = stock[part]
        need(
            row["primary_param"] == f"R={value} Ohm"
            and row["footprint"] == "Resistor_SMD:R_0603_1608Metric"
            and float(row["v_max"]) >= 12.6,
            "rating",
        )
        need(
            float(row["secondary_param"].split("=")[1].split()[0]) >= 0.1
            and any(x in row["notes_objective"] for x in ("+/-1%", "+/-0.1%")),
            "parts",
        )
        records[part] = pin(row)
    return dict(files=core._index(visible), parts=records, comparator=pin(ic))


def compute(design):
    a, b, c = design
    p, t, r, x, y, z, w = SIGNS * np.array((a, 11500, 11500, b, 6040, c, 6040))[:, None, None]
    load = 1 / np.where(NETWORK == 0, np.inf, NETWORK)
    node = (SUPPLY / p + EXTERNAL * load) / (1 / p + 1 / (r + t) + load)
    node[:, :, 5] = 0
    pin_i = (node - EXTERNAL) * load
    pin_i[:, :, 5] = (SUPPLY / p)[:, :, 0]
    sense = node / (1 + t / r)
    low = LOGIC / (1 + x / y)
    high = LOGIC / (1 + z / w)
    voltages = (
        sense[:, :, :2] - low,
        high - sense[:, :, :2],
        sense[:, :, 2:4] - high,
        sense[:, :, 4:5] - high,
        low - sense[:, :, 5:6],
        low - sense[:, :, 6:7],
        sense[:, :, 7:8] - high,
    )
    common = np.minimum(np.minimum(SUPPLY - sense, SUPPLY - low), SUPPLY - high) - 2
    power = max(
        float(np.max(v * v / res))
        for v, res in (
            (SUPPLY - node, p),
            (node - sense, t),
            (sense, r),
            (LOGIC - low, x),
            (low, y),
            (LOGIC - high, z),
            (high, w),
        )
    )
    values = [round(float(v.min()) * 1000 - 15, 6) for v in voltages] + [
        round(5000 - float(np.max(np.abs(pin_i[:, :, 4:]))) * 1e6, 6),
        round(float(common.min()) * 1000, 6),
        round(100 - 1000 * power, 6),
    ]
    raw = np.stack(np.broadcast_arrays(node, sense, low, high, pin_i), axis=-1).reshape(4, 1024, 5)
    return values, raw


def close(a, b):
    need(
        all(abs(x - y) <= 1.01e-6 and (x < 0) == (y < 0) for x, y in zip(a, b, strict=True)),
        "different limits",
    )


def sweep():
    rows = []
    failures = Counter()
    hits = Counter()
    for design in product(*f.DOMAINS):
        marks, _ = compute(design)
        close(marks, model.measure(design))
        issues = model.failed(marks)
        failures.update(issues)
        hits[str(design[0])] += int(not issues)
        rows.append([design, marks])
    return dict(
        total=len(rows),
        passed=sum(hits.values()),
        limiting=dict(failures),
        feed=dict(hits),
        conditions=4096 * len(rows),
        table=pin(rows),
    )


def simulate(rows):
    output = []
    for entry, design in zip(rows["measurements"], f.PROBES, strict=True):
        need(entry["design"] == list(design) and len(entry["groups"]) == 16, "probe")
        points = list(f.corners(design))
        for i, g in enumerate(entry["groups"]):
            need(digest(spice.deck(points[64 * i : 64 * (i + 1)])[0]) == g["deck"], "deck")
        raw = np.array([g["nano"] for g in entry["groups"]])
        need(raw.shape == (16, 4, 320) and raw.dtype.kind == "i", "shape")
        net = raw.transpose(1, 0, 2).reshape(4, 1024, 5)
        margins, expected = compute(design)
        difference = np.max(np.abs(expected * 1e9 - net), axis=(0, 1))
        need(float(difference.max()) < 1, "solver disagreement")
        output.append(
            dict(
                values=list(design),
                voltage_nv=round(float(difference[:4].max()), 6),
                current_na=round(float(difference[4]), 6),
                failures=model.failed(margins),
                reserves=margins,
            )
        )
    need(any(r["failures"] for r in output) and any(not r["failures"] for r in output), "controls")
    return output
