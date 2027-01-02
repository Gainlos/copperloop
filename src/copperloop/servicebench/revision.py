"""Stock identity changes on a frozen local project. No routing or firmware edits."""

import csv
import io

import sexpdata as sx

from ..hubeco import layout
from ..transferlab.contract import need
from . import policy

MUTABLE = ("bom.csv", "board.kicad_pcb", "board.kicad_sch")
FIELDS = ("Value", "MPN", "Datasheet")


def orderbook(blob):
    reader = csv.DictReader(io.StringIO(blob.decode()), strict=True)
    need(reader.fieldnames == ["reference", "manufacturer", "mpn", "value", "footprint"], "columns")
    items = list(reader)
    need(all(None not in row and all(row.values()) for row in items), "missing or extra data")
    index = {row["reference"]: row for row in items}
    need(len(index) == len(items) == 83, "order size")
    return index


def replace(source, changes):
    policy.apply(changes)
    if not changes:
        return dict(source)
    bill = orderbook(source["bom.csv"])
    catalog = {r: dict(bill[donor]) for r, donor in policy.STOCK.items()}
    next_files = dict(source)
    for key, kind in zip(MUTABLE[1:], ("footprint", "symbol"), strict=True):
        obj = sx.loads(source[key].decode())
        items = layout.refs(obj, kind)
        labels = {
            r: {field: layout.prop(items[ref], field) for field in FIELDS}
            for r, ref in policy.STOCK.items()
        }
        for ref, ohms in changes.items():
            part = items[ref]
            for field in FIELDS:
                layout.named(part, "property")[field][2] = labels[ohms][field]
            if kind == "symbol":
                layout.get(part, "lib_id")[1] = "Dockwright:" + catalog[ohms]["mpn"]
        next_files[key] = layout.encoded(obj)
    for ref, val in changes.items():
        bill[ref] = {**catalog[val], "reference": ref}
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(next(iter(bill.values()))), lineterminator="\n")
    writer.writeheader()
    writer.writerows(bill.values())
    next_files["bom.csv"] = buf.getvalue().encode()
    return next_files
