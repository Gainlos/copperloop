"""Standalone red indicator sourcing from the public three-lot order only."""

import csv
import hashlib
import itertools
import json
import math
import runpy
import sys
from pathlib import Path

# Reuse only the public KiCad syntax parser. Neither file imports the evaluator.
syntax = runpy.run_path(str(Path(__file__).with_name("receiver.py")))
children = syntax["all_nodes"]


def extract(path, board):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != board["board_sha256"]:
        raise ValueError("Unexpected board")
    doc = syntax["parse"](raw.decode("utf8"))
    footprints = {}
    for fp in children(doc, "footprint"):
        labels = {p[1]: p[2] for p in children(fp, "property")}
        ref = labels["Reference"]
        if ref in ("D910", "R910"):
            if ref in footprints or len(children(fp, "at")[0]) != 3:
                raise ValueError("Ambiguous or nonzero footprint rotation")
            pads = {
                children(p, "net")[0][-1]: [
                    round(float(v) * 1000) for v in children(p, "at")[0][1:]
                ]
                for p in children(fp, "pad")
            }
            footprints[ref] = (labels["Value"], pads)
    value, nets = footprints["R910"]
    _, pads = footprints["D910"]
    (signal,) = set(pads) - {"GND"}
    if set(nets) != {signal, board["rail"]}:
        raise ValueError("Disconnected series resistor")
    ohms = float(value[:-1]) * {"R": 1, "k": 1000}[value[-1]]
    return dict(resistance=ohms, cathode=pads["GND"], anode=pads[signal])


def fits(requirements, lands, part, deg):
    axis = [round(math.cos(math.radians(deg))), round(math.sin(math.radians(deg)))]
    spans = [part["contact_length"], part["contact_width"]]
    if axis[1]:
        spans.reverse()
    error = requirements["placement_error"]
    half = requirements["land_core_side"] / 2
    for sign, pole in ((1, "cathode"), (-1, "anode")):
        for dx, dy in itertools.product((-error, error), repeat=2):
            area = 1
            for a, delta, pad, width in zip(axis, [dx, dy], lands[pole], spans, strict=True):
                middle = sign * part["cathode_side"] * a * part["spacing"] / 2 + delta
                area *= max(
                    0, min(middle + width / 2, pad + half) - max(middle - width / 2, pad - half)
                )
            if 100 * area < requirements["min_coverage_percent"] * math.prod(spans):
                return False
    return True


def current(source, ohms, part, bench, factor):
    # Newton iteration on diode voltage. Model the series resistance separately.
    scale = bench["n"] * 8.617333262e-5 * (273.15 + bench["temperature_c"])
    sat = part["saturation_a"] * factor
    resistance = ohms + bench["series_ohm"]
    v = min(source, scale * math.log1p(source / resistance / sat))
    for _ in range(32):
        drop = sat * math.expm1(v / scale)
        step = (v + resistance * drop - source) / (1 + resistance * (drop + sat) / scale)
        v -= step
        if abs(step) < 1e-13:
            return sat * math.expm1(v / scale)
    raise ValueError("No convergence")


def compliant(lot, ohms, part):
    if part["height"] > lot["height_limit"]:
        return False
    b = lot["branch"]
    for x, y, z in itertools.product((-1, 0, 1), (-1, 0, 1), [1, *b["saturation_factors"]]):
        voltage = lot["rail_v"] * (1 + x * b["rail_fraction"])
        r = ohms * (1 + y * b["resistance_fraction"])
        on = current(voltage, r, part, b, z)
        off = current(b["off_v"], r, part, b, z)
        fault = voltage / r
        if not b["on_min_a"] <= on <= min(b["on_max_a"], part["rating_ua"] * 1e-6):
            return False
        if (
            off > b["off_max_a"]
            or fault > b["fault_max_a"]
            or max(on, off, fault) ** 2 * r > b["resistor_max_w"]
        ):
            return False
    return True


def propose(data, records, policy):
    catalogue = data["catalogue"]
    lots = data["boards"]
    options = {}
    for key, lot in lots.items():
        choices = []
        for sku, part in catalogue.items():
            if part["stock"] < lot["quantity"] or not compliant(
                lot, records[key]["resistance"], part
            ):
                continue
            for deg in data["angles"]:
                if fits(data, records[key], part, deg):
                    choices.append((part["cents"] * lot["quantity"], sku, deg))
        options[key] = sorted(choices)
    if policy == "greedy":
        left = {k: p["stock"] for k, p in catalogue.items()}
        selection = []
        for key, rows in options.items():
            choice = next(item for item in rows if left[item[1]] >= lots[key]["quantity"])
            selection.append(choice)
            left[choice[1]] -= lots[key]["quantity"]
    elif policy == "global":
        allowed = []
        for trial in itertools.product(*options.values()):
            demand = {}
            for lot, (_, sku, _) in zip(lots.values(), trial, strict=True):
                demand[sku] = demand.get(sku, 0) + lot["quantity"]
            total = sum(c for c, _, _ in trial)
            if total <= data["budget_cents"] and all(
                q <= catalogue[k]["stock"] for k, q in demand.items()
            ):
                allowed.append((total, trial))
        _, selection = min(allowed)
    else:
        raise ValueError("Unknown allocation strategy")
    return dict(
        options=options,
        assignment={k: [sku, deg] for k, (_, sku, deg) in zip(lots, selection, strict=True)},
    )


def run(folder, policy):
    data = json.loads((folder / "requirements.json").read_bytes())
    records = {}
    for key, lot in data["boards"].items():
        (path,) = (folder / key).glob("*.kicad_pcb")
        records[key] = extract(path, lot)
    plan = propose(data, records, policy)
    files = {}
    for name in ("bom.csv", "placements.csv"):
        path = folder / name
        with path.open(newline="") as stream:
            rows = list(csv.reader(stream))
        for row in rows[1:]:
            sku, angle = plan["assignment"][row[0]]
            row[2] = sku
            if name == "placements.csv":
                row[3] = str(angle)
        with path.open("w", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows(rows)
        files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return dict(policy=policy, bindings=records, files=files, **plan)


if __name__ == "__main__":
    print(json.dumps(run(Path.cwd(), sys.argv[1])))
