"""Translate named part roles to fixed, validated participant catalog rows."""

import csv
import io

from ..blind.workorder import parse
from ..leverlab import fixture as f
from ..transferlab.contract import need

NETS = {
    "J3": ["LEVER", "GND"],
    "J5": ["V12", "V5", "BRAKE", "GND"],
    "R1": ["V12", "LEVER"],
    "R2": ["LEVER", "SENSE"],
    "R3": ["SENSE", "GND"],
    "R4": ["V5", "LOW"],
    "R5": ["LOW", "GND"],
    "R6": ["V5", "HIGH"],
    "R7": ["HIGH", "GND"],
    "R8": ["V5", "BRAKE"],
    "C1": ["V12", "GND"],
    "C2": ["V5", "GND"],
    "U1": ["BRAKE", "LOW", "SENSE", "GND", "HIGH", "SENSE", "BRAKE", "V12"],
}
FIXED = {
    "J3": "1715721",
    "J5": "1715747",
    "U1": "LM393BDR",
    "C1": "CL10B104KB8NNNC",
    "C2": "CL10B104KB8NNNC",
    "R8": f.PARTS[11500],
}
COLUMNS = ["reference", "manufacturer", "mpn", "value", "footprint"]


def catalog(visible):
    all_codes = set(f.PARTS.values()) | set(FIXED.values())
    selected = {}
    for name in ("connectors_mechanics", "resistors_shunts", "capacitors", "ics_analog_signal"):
        for row in csv.DictReader(io.StringIO(visible[f"parts/{name}.csv"].decode())):
            mpn = row["mpn"]
            if mpn in all_codes:
                need(mpn not in selected, "duplicate stock")
                pins = parse(row["pin_map"])
                selected[mpn] = dict(
                    manufacturer=row["manufacturer"],
                    footprint=row["footprint"],
                    pins=[pins[str(i)] for i in range(1, len(pins) + 1)],
                )
    need(selected.keys() == all_codes, "missing stock")
    return selected


def build(stock, design):
    ohms = {f"R{n}": v for n, v in enumerate(f.values(design), 1)}
    ohms["R8"] = 11500
    codes = {**FIXED, **{k: f.PARTS[v] for k, v in ohms.items()}}
    parts = {}
    for ref, nets in NETS.items():
        code = codes[ref]
        item = stock[code]
        need(len(item["pins"]) == len(nets), "pins")
        value = code
        if ref in ohms:
            value = f"{ohms[ref] / 1000:g}k"
        if ref.startswith("C"):
            value = "100n"
        parts[ref] = dict(mpn=code, value=value, **item, nets=list(nets))
    return parts


def bom(items):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for ref in sorted(items):
        writer.writerow(dict(reference=ref, **items[ref]))
    return buffer.getvalue().encode()
