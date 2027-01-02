"""Verify a structural extension after normalization by KiCad 10."""

import json
import math
from collections import Counter
from hashlib import sha256
from itertools import pairwise

from sexpdata import dumps, loads
from shapely import LineString

from ..assembly.schematic import _uuid
from ..assembly.verify import _netlist
from ..board import child, children, read_board
from ..corpus.networks import native
from ..receivers.artifacts import prepare, warning_signature
from . import layout, render
from .spec import SIGNAL, WIDTH, D, R


def _digest(values):
    return sha256(json.dumps(sorted(values), separators=(",", ":")).encode()).hexdigest()


def _reference(fp):
    return next(p[2] for p in children(fp, "property") if p[1] == "Reference")


def _summary(root, board, parts, pins, excluded):
    # Keep *all* old S-expressions, including filled zones and physical rule settings.
    protected = [
        sha256(dumps(obj).encode()).hexdigest() for obj in root[1:] if id(obj) not in excluded
    ]
    return dict(
        board=_digest(protected),
        objects=len(protected),
        rules=sha256(board.with_suffix(".kicad_pro").read_bytes()).hexdigest(),
        parts=_digest((r, v) for r, v in parts.items() if r not in (R, D)),
        pins=_digest((key, v) for key, v in pins.items() if key[0] not in (R, D)),
        warnings=warning_signature(board.parent),
    )


def baseline(order, board):
    parts, pins = _netlist(board.parent / "scan.xml")
    root = read_board(board)
    if any(r in parts for r in (R, D)) or any(
        _reference(fp) in (R, D) for fp in children(root, "footprint")
    ):
        raise ValueError("Extension references already used")
    if SIGNAL in pins.values():
        raise ValueError("Extension net already exists")
    _clean(order, board, required=True)
    return _summary(root, board, parts, pins, set())


def start(order, demos, dest):
    board = prepare(order.project, demos, dest)
    native(board, match_by_pins=True)
    return board, baseline(order, board), layout.scene(board)


def _clean(order, board, *, required=False):
    drc = json.loads((board.parent / "scan.drc.json").read_bytes())
    erc = json.loads((board.parent / "scan.erc.json").read_bytes())
    items = [v for s in erc["sheets"] for v in s["violations"]]

    def counts(issues):
        return dict(Counter(v["severity"] + "/" + v["type"] for v in issues))

    record = dict(
        drc=counts(drc["violations"]),
        erc=counts(items),
        parity=len(drc["schematic_parity"]),
        opens=len(drc["unconnected_items"]),
        errors=sum(
            v["severity"] == "error" or bool(v.get("excluded")) for v in items + drc["violations"]
        ),
    )
    ok = (
        bool(erc["sheets"])
        and not any(record[k] for k in ("errors", "parity", "opens"))
        and all(record[k] == order.project.source[k] for k in ("drc", "erc"))
    )
    if required and not ok:
        raise ValueError("Unexpected pristine board condition")
    return ok, record


def _pinout(fp):
    pads = children(fp, "pad")
    if sorted(p[1] for p in pads) != ["1", "2"]:
        raise ValueError("Expected two distinct terminals")
    return {p[1]: child(p, "net")[1] for p in pads}


def _device(fp, loc):
    values = {p[1]: p[2] for p in children(fp, "property")}
    r = values["Reference"]
    raw = render._footprint(r, values["Value"], loc, (_pinout(fp)["1"], _pinout(fp)["2"]))

    expected = loads(raw)
    if (
        child(fp, "at")[1:] != loc[:2]
        or child(fp, "layer")[1] != "F.Cu"
        or fp[1] != expected[1]
        or child(fp, "uuid") != child(expected, "uuid")
    ):
        return False

    def pads(obj):
        return sorted(
            (
                p[1],
                str(p[2]),
                str(p[3]),
                *[child(p, k)[1:] for k in ("at", "size", "layers", "roundrect_rratio")],
            )
            for p in children(obj, "pad")
        )

    return pads(fp) == pads(expected)


def _anchor(order, snapshot, data):
    if not data or not all(data["paths"]):
        return False
    a, b, c = data["paths"]
    (rp, rm), (dm, dg) = layout.ends(data["place"][R]), layout.ends(data["place"][D])
    if data["reverse"]:
        dm, dg = dg, dm
    return (
        (tuple(a[0]), order.rail) in snapshot.pins.values()
        and (tuple(c[-1]), "GND") in snapshot.pins.values()
        and (tuple(a[-1]), tuple(b[0]), tuple(b[-1]), tuple(c[0])) == (rp, rm, dm, dg)
        and all(snapshot.area.covers(LineString(points)) for points in data["paths"])
    )


def preserved(original, summary):
    return original.keys() == summary.keys() and all(
        original[k] == summary[k] for k in original if k != "warnings"
    )


def inspect(order, board, original, snapshot, data):
    ok, report = _clean(order, board)
    root = read_board(board)
    parts, pins = _netlist(board.parent / "scan.xml")
    new = [fp for fp in children(root, "footprint") if _reference(fp) in (R, D)]
    ignore = {id(fp) for fp in new}
    segments = {}
    requests = {}
    labels = {}
    pairs = {}
    matching = False
    placement = False
    observed = None
    if data:
        for ref, value, a, b in render.devices(order, data):
            labels[ref] = ("CLX:" + render.package(ref, data["place"][ref]), value)
            pairs[ref, "1"] = a
            pairs[ref, "2"] = b
        for j, (net, points) in enumerate(
            zip((order.rail, SIGNAL, "GND"), data["paths"], strict=True)
        ):
            for k, (a, b) in enumerate(pairwise(points)):
                requests[_uuid(f"trace{j}/{k}")] = (net, a, b, WIDTH, "F.Cu")
        for t in children(root, "segment"):
            uid = child(t, "uuid")[1]
            if uid not in requests or uid in segments:
                continue
            segments[uid] = (
                child(t, "net")[1],
                child(t, "start")[1:],
                child(t, "end")[1:],
                child(t, "width")[1],
                child(t, "layer")[1],
            )
            ignore.add(id(t))
        physical = {}
        terminals = {}
        for fp in new:
            props = {p[1]: p[2] for p in children(fp, "property")}
            ref = props["Reference"]
            physical[ref] = fp[1], props["Value"]
            terminals.update({(ref, pin): name for pin, name in _pinout(fp).items()})
        matching = (
            len(new) == 2
            and labels == physical == {ref: parts.get(ref) for ref in labels}
            and pairs == terminals == {key: pins.get(key) for key in pairs}
        )
        a, b = (data["place"][r] for r in (R, D))
        placement = not (
            layout.occupied(snapshot, a)
            or layout.occupied(snapshot, b)
            or layout.rectangle(a).intersects(layout.rectangle(b))
        )
        if matching and all(_device(fp, data["place"][_reference(fp)]) for fp in new):
            observed = dict(
                resistor=physical[R][1], led=physical[D][1], reverse=terminals[D, "1"] == SIGNAL
            )
    summary = _summary(root, board, parts, pins, ignore)
    gates = dict(
        added=bool(data),
        native_clean=ok,
        protected=preserved(original, summary),
        warnings=original["warnings"] == summary["warnings"],
        terminals=matching,
        placement=placement,
        copper=segments == requests and _anchor(order, snapshot, data),
        readback=observed is not None,
    )
    return dict(
        report=report,
        original=original,
        readback=summary,
        devices=observed,
        gates=gates,
        saved_sha256=sha256(board.read_bytes()).hexdigest(),
        trace_mm=round(sum(math.dist(a, b) for _, a, b, _, _ in segments.values()), 6),
    )
