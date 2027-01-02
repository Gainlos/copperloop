"""Independently re-read the engineering deliverables and reject mismatched receipts."""

from copy import deepcopy

import sexpdata as sx

from ..docking.contract import pin
from ..hubeco import layout as l
from ..leverboard import controls
from ..netwindow import nodes
from ..revision import core
from ..transferlab.contract import need
from . import recover as r


def capture(root, source, stock, jobs):
    expected = {f"N{n:02d}": job for n, job in enumerate(jobs, 1)}
    need(not root.is_symlink() and {k.name for k in root.iterdir()} == expected.keys(), "scope")
    return {key: r.read(root / key, source, stock, job) for key, job in expected.items()}


def defects(files):
    yield from controls.mutations(files)
    board = sx.loads(files[r.BOARD].decode())
    signal = l.refs(board, "footprint")["R4"]
    node = l.get(l.named(signal, "pad")["1"], "net")
    table = {row[2]: row[1] for row in l.children(board, "net")}
    for net in ("SENSE", "V5"):
        bad = deepcopy(board)
        pad = l.named(l.refs(bad, "footprint")["R4"], "pad")["1"]
        l.get(pad, "net")[1:] = [table[net], net]
        yield "move_" + net, {**files, r.BOARD: l.encoded(bad)}
    for net in (node[2], "BRAKE"):
        cut = deepcopy(board)
        trace = next(
            seg for seg in l.children(cut, "segment") if l.get(seg, "net")[1] == table[net]
        )
        cut.remove(trace)
        yield "missing_" + net, {**files, r.BOARD: l.encoded(cut)}
    sch = sx.loads(files[r.SHEET].decode())
    target = next(
        row for row in l.children(sch, "global_label") if tuple(l.get(row, "at")[1:3]) == r.AT[1]
    )
    target[1] = "GND"
    yield "label", {**files, r.SHEET: l.encoded(sch)}


def rejection(files, source, stock):
    original = r.inspect(files, source, stock)
    need(original["topology"] == ["HIGH", "LOW", "V5"], "control fixture")
    result = {}
    for name, bad in defects(files):
        need(files != bad, "unchanged control")
        try:
            r.inspect(bad, source, stock)
        except ValueError as exc:
            result[name] = str(exc)
        else:
            raise ValueError("control accepted: " + name)
    return result


def rows(batch, reference):
    result = []
    need(len(batch) == len(reference["jobs"]) == 13, "jobs")
    for i, job in enumerate(reference["jobs"]):
        key = f"N{i + 1:02d}"
        item = batch[key]
        doc = item["check"]
        top, design = job
        need([doc["topology"], doc["design"]] == job, "selection")
        need(doc["changed"] == r.changed_nets(top) and doc["pinout"] == r.pinout(top), "wiring")
        stats = r.native(item["reports"], doc["pinout"])
        actual, where = nodes.summarize(design, top)
        obs = reference["observations"][i]
        need(
            actual == doc["margins"] == obs["margins"] and where == doc["points"] == obs["points"],
            "electrical",
        )
        qualified = next(t["qualified"] for t in reference["networks"] if t["topology"] == top)
        result.append(
            dict(
                key=key,
                feasible=qualified,
                native=stats,
                **{
                    k: doc[k]
                    for k in ("topology", "design", "margins", "segments", "vias", "mm", "changed")
                },
            )
        )
    return result


def evaluate(a, b, source, stock, reference):
    first, second = [capture(p, source, stock, reference["jobs"]) for p in (a, b)]
    need(pin(first) == pin(second), "batches")
    files = core._read_snapshot(a / "N07" / "project", first["N07"]["check"]["files"])
    negatives = rejection(files, source, stock)
    return dict(
        batch=first,
        replicas=[pin(first), pin(second)],
        controls=negatives,
        rows=pin(rows(first, reference)),
    )
