"""Verify the disclosed design inventory against the participant-only catalog."""

import csv
import io

from ci.leverlab import context
from copperloop.blind.workorder import parse
from copperloop.docking.contract import pin
from copperloop.lightlab import stock as s
from copperloop.revision import core
from copperloop.transferlab.contract import need


def parts(visible):
    stock = {}
    for name, raw in visible.items():
        if name.startswith("parts/"):
            for row in csv.DictReader(io.StringIO(raw.decode())):
                stock.setdefault(row["mpn"], []).append(row)
    palette = {**s.CODES, **s.SHUNTS}
    codes = set(palette.values()) | {s.NTC} | {mpn for mpn, _ in s.FIXED.values()}
    records = {}
    for code in sorted(codes):
        (row,) = stock[code]
        pins = parse(row["pin_map"])
        need(set(pins) == {str(i + 1) for i in range(len(pins))}, "pins")
        records[code] = dict(
            manufacturer=row["manufacturer"],
            footprint=row["footprint"],
            pins=[pins[str(i + 1)] for i in range(len(pins))],
            row=pin(row),
        )
    for mpn, nets in s.FIXED.values():
        need(len(records[mpn]["pins"]) == len(nets), "pin count")
    for ref, pins in {
        "U2": ["SW", "GND", "CTRL", "SET", "VIN"],
        "U3": ["B2", "GND", "B1", "A", "VCC", "S"],
        "U4": ["CATHODE", "ANODE", "FLOAT_OR_ANODE"],
        "D1": ["K", "A"],
    }.items():
        need(records[s.FIXED[ref][0]]["pins"] == pins, "pin map")
    for v, mpn in palette.items():
        row = stock[mpn][0]
        need(row["primary_param"] == f"R={v:g} Ohm", "resistance")
        tol = "0.1%" if mpn.startswith("TNPW") else "1%"
        need(row["notes_objective"].endswith("+/-" + tol), "tolerance")
    return dict(source=core._index(visible), stock=records)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    core._write_record(Path(sys.argv[1]), parts(context()[1]))
