"""Verify saved stock identities independently of the program writing the project."""

import sexpdata as sx

from ..docking.contract import pin
from ..hubeco import layout
from ..revision import core
from ..transferlab.contract import need
from . import policy, revision


def examine(files, source):
    original = revision.orderbook(source["bom.csv"])
    bill = revision.orderbook(files["bom.csv"])
    stock = {original[d]["mpn"]: ohms for ohms, d in policy.STOCK.items()}
    need(list(bill) == list(original) and len(stock) == 8, "references")
    fitted = {}
    for ref in policy.PADS:
        item = bill[ref]
        need(item["mpn"] in stock, "unknown stock")
        value = stock[item["mpn"]]
        donor = original[policy.STOCK[value]]
        need(
            item == {**donor, "reference": ref} and item["footprint"] == original[ref]["footprint"],
            "identity",
        )
        fitted[ref] = value
    parts = policy.changes(tuple(fitted.values()))
    policy.apply(parts)
    for ref in original.keys() - set(policy.PADS):
        need(original[ref] == bill[ref], "non-target item")
    need(
        files.keys() == source.keys()
        and all(files[k] == source[k] for k in source.keys() - set(revision.MUTABLE)),
        "fixed files",
    )
    for file, kind in zip(revision.MUTABLE[1:], ("footprint", "symbol"), strict=True):
        base = sx.loads(source[file].decode())
        live = sx.loads(files[file].decode())
        old = layout.refs(base, kind)
        new = layout.refs(live, kind)
        need(
            new.keys() == old.keys() and len(new) == len(layout.children(live, kind)),
            "duplicate or missing part",
        )
        for ref, value in fitted.items():
            before, now = old[ref], new[ref]
            fields = layout.named(now, "property")
            need(len(fields) == len(layout.children(now, "property")), "duplicate property")
            donor = old[policy.STOCK[value]]
            for label in revision.FIELDS:
                need(layout.prop(now, label) == layout.prop(donor, label), "cross-file consistency")
                fields[label][2] = layout.prop(before, label)
            if kind == "symbol":
                need(layout.get(now, "lib_id")[1] == layout.get(donor, "lib_id")[1], "library")
                layout.get(now, "lib_id")[1] = layout.get(before, "lib_id")[1]
        need(layout.encoded(live) == layout.encoded(base), "structure")
    return parts


def seal(folder, prior, tasks):
    inventory = {pin(c): c for t in tasks.values() for c in t["solutions"]}
    need(
        not folder.is_symlink() and {d.name for d in folder.iterdir()} == set(inventory),
        "set of projects",
    )
    root = folder / pin({}) / "project"
    src = core._read_snapshot(root, prior["summary"]["files"])
    entries = {}
    for key, edits in inventory.items():
        current = folder / key
        need(
            current.is_dir()
            and not current.is_symlink()
            and {p.name for p in current.iterdir()} == {"check.json", "project"},
            "project folder",
        )
        record = core._read_record(current / "check.json")
        need(
            pin(record["changes"]) == key and pin(record["reports"]) == pin(prior["submitted"]),
            "different native outcome",
        )
        files = core._read_snapshot(current / "project", record["files"])
        need(pin(examine(files, src)) == key, "edit attribution")
        need(files == revision.replace(src, edits), "noncanonical output")
        entries[key] = dict(changes=edits, files=record["files"], receipt=pin(record))
    return entries
