"""Pick from the visible order book by storage reserve before producing the board."""

import csv
import hashlib
import itertools
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

PAD = "Capacitor_SMD:C_1206_3216Metric"
CURRENT = "CL31A226KPHNNNE"
LOCAL = "CL10A105KO8NNNC"
SLOTS = ("C2", "C3", "C4")


def number(s):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,2})?", s):
        raise ValueError("quantity")
    return Decimal(s)


def scalar(x, scale):
    d = number(x) * scale
    if d <= 0 or d != int(d) or d > 10**9:
        raise ValueError("units")
    return int(d)


def part(row):
    name = row["mpn"]
    if not re.fullmatch("[A-Za-z0-9_-]{1,40}", name):
        raise ValueError("order_code")
    p = row["primary_param"]
    match = re.fullmatch(r"C=([0-9eE.+-]+) F", p)
    if match:
        pf = scalar(match[1], 10**12)
    else:
        micro = re.fullmatch(r"([0-9.]+) [uµ]F(?: nominal)?", p)
        if not micro:
            raise ValueError("capacitance")
        pf = scalar(micro[1], 10**6)
    info = row["secondary_param"] + " " + row["notes_objective"]
    tolerances = re.findall(r"(?:±|\+/-)([0-9.]+)%", info)
    if len(tolerances) != 1:
        raise ValueError("tolerance")
    ppm = scalar(tolerances[0], 10000)
    if ppm > 300000 or json.loads(row["pin_map"]) not in (
        {"1": "1", "2": "2"},
        {"1": "T1", "2": "T2"},
    ):
        raise ValueError("unknown_terminal_or_tolerance")
    return dict(
        mpn=name, pf=pf, ppm=ppm, mv=scalar(row["v_max"], 1000), um=scalar(row["height_mm"], 1000)
    )


def catalogue(rows):
    parts = {}
    counts = Counter()
    for row in rows:
        if row["footprint"] != PAD or "MLCC" not in row["family"].split():
            counts["pattern_or_family"] += 1
            continue
        try:
            p = part(row)
        except ValueError:
            counts["missing_data"] += 1
            continue
        if p["um"] > 1800 or p["mv"] < 4200:
            counts["rating"] += 1
            continue
        if p["mpn"] in parts:
            raise ValueError("duplicate_part")
        parts[p["mpn"]] = p
    if CURRENT not in parts or parts[CURRENT]["pf"] != 22000000:
        raise ValueError("existing_part")
    (local,) = [r for r in rows if r["mpn"] == LOCAL]
    fixed = part(local)
    if (fixed["pf"], fixed["ppm"]) != (1000000, 100000):
        raise ValueError("bypass")
    return parts, fixed, dict(counts)


def metrics(values, fixed):
    group = (*values, fixed)
    low = sum(x["pf"] * (1000000 - x["ppm"]) for x in group)
    high = sum(x["pf"] * (1000000 + x["ppm"]) for x in group)
    if low < 10**12 or high > 200 * 10**12:
        return None
    # The original v73 stress envelope. mV per load step, before depletion.
    rise = 3267 - 250 * (200 * 1.01303 + 50) / 1000 - 225 * 5 / 1000 - 3135
    fall = 3465 - 3333 + 25 * (200 * 0.98697 + 50) / 1000 - 225 * 5 / 1000
    pf = sum(x["pf"] for x in group)
    # 10 us at 25% and 20 us at 50% impose the same limit.
    threshold = min(rise, fall) * pf / 1000000 * 0.25 / 225
    return dict(
        nominal_pf=pf,
        low_pf=low // 1000000,
        high_pf=(high + 999999) // 1000000,
        limit_ns=round(1000 * threshold, 3),
        within=threshold >= 10,
    )


def select(rows):
    parts, fixed, rejected = catalogue(rows)
    total = outside = feasible = 0
    ranked = []
    histogram = Counter()
    for ids in itertools.combinations_with_replacement(sorted(parts), 3):
        total += 1
        group = [parts[i] for i in ids]
        record = metrics(group, fixed)
        if record is None:
            outside += 1
            continue
        if not record["within"]:
            continue
        feasible += 1
        edits = sum(m != CURRENT for m in ids)
        new = len(set(ids) - {CURRENT})
        histogram[str(edits)] += 1
        ranked.append(((edits, new, -record["limit_ns"], ids), group, record))
    summary = dict(
        rows=len(rows),
        eligible=len(parts),
        rejected=rejected,
        combinations=total,
        outside=outside,
        feasible=feasible,
        histogram=dict(histogram),
        original=metrics([parts[CURRENT]] * 3, fixed),
    )
    if not ranked:
        return dict(summary=summary, action="defer")
    _, members, record = min(ranked, key=lambda r: r[0])
    assigned = dict(zip(SLOTS, sorted(members, key=lambda x: (-x["pf"], x["mpn"])), strict=True))
    change = {k: p["mpn"] for k, p in assigned.items() if p["mpn"] != CURRENT}
    return dict(
        summary=summary,
        action="change" if change else "keep",
        items=assigned,
        metrics=record,
        replacement=change,
    )


def run():
    root = Path("/app/given/parts/capacitors.csv")
    with root.open(newline="", encoding="utf-8-sig") as f:
        decision = select(list(csv.DictReader(f)))
    decision["source"] = hashlib.sha256(root.read_bytes()).hexdigest()
    return decision


def apply(decision):
    import seed as design

    if decision["action"] != "change":
        raise ValueError("no_order")
    for ref, mpn in decision["replacement"].items():
        x, y, angle, model, nets = design.SITES[ref]
        if model != CURRENT or ref not in SLOTS:
            raise ValueError("order")
        design.SITES[ref] = (x, y, angle, mpn, nets)
    design.outputs(Path("/app/output/dock"))


if __name__ == "__main__":
    import sys

    order = run()
    if sys.argv[1] == "select":
        print(json.dumps(order, sort_keys=True))
    elif sys.argv[1] == "apply":
        apply(order)
    else:
        raise ValueError("unknown mode")
