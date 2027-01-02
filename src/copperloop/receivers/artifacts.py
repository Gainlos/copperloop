"""Recover terminal bindings from physical and schematic outputs for the public cohort."""

import json
import math
from hashlib import sha256
from pathlib import Path

from ..assembly.verify import _netlist
from ..board import child, children, read_board
from ..corpus.networks import copy_project, native, parse_value, pin_groups
from ..sense.artifact import _edit, preserved_digest


def prepare(bench, root, dest):
    source = bench.source
    board, identity = copy_project(root, source["source"], dest)
    if identity != source["digest"]:
        raise ValueError("Source project digest mismatch")
    return board


def rewrite(bench, board, choices):
    task = bench.circuit
    task.validate(choices)
    sheet = board.parent / bench.sheet if bench.sheet else board.with_suffix(".kicad_sch")
    for path in (board, sheet):
        text = path.read_bytes().decode("utf8")
        for ref, label in choices.items():
            if label != task.initial[ref]:
                text = _edit(text, ref, label)
        path.write_bytes(text.encode("utf8"))


def _mappings(bench):
    mapped = {}
    for i, branch in enumerate(bench.branches, 1):
        label = "OUT" if bench.dynamic else f"OUT{i}"
        mapped[branch.series] = {branch.signal: label, branch.source: "VIN"}
        mapped[branch.shunt] = {branch.signal: label, "GND": "GND"}
        for ref, _ in branch.extra:
            if ref in bench.circuit.initial:
                mapped[ref] = {branch.signal: label, "GND": "GND"}
    return mapped


def extract(bench, board, choices):
    task = bench.circuit
    parts, pins = _netlist(board.parent / "scan.xml")
    footprints = children(read_board(board), "footprint")
    physical, schematic = pin_groups(footprints, pins)
    for branch in bench.branches:
        terminal = (branch.port, branch.pin)
        expected = {
            terminal,
            (branch.series, "2" if bench.dynamic else "1"),
            (branch.shunt, "1"),
            *branch.extra,
        }
        if physical[branch.signal] != expected or schematic[branch.signal] != expected:
            raise ValueError("Signal boundary changed")
    names = _mappings(bench)
    records = {}
    for fp in footprints:
        fields = {p[1]: p[2] for p in children(fp, "property")}
        ref = fields["Reference"]
        if ref not in names:
            continue
        pads = sorted(children(fp, "pad"), key=lambda p: p[1])
        if ref in records or [p[1] for p in pads] != ["1", "2"]:
            raise ValueError("Unexpected terminals")
        label = fields["Value"]
        value = parse_value(ref[0], label)
        chosen = parse_value(ref[0], choices[ref])
        if (
            value is None
            or chosen is None
            or not math.isclose(value, chosen, abs_tol=0, rel_tol=1e-14)
        ):
            raise ValueError("Value readback mismatch")
        if parts[ref] != (fp[1], label):
            raise ValueError("Schematic and layout part mismatch")
        pair = [child(p, "net")[1] for p in pads]
        if pair != [pins[ref, "1"], pins[ref, "2"]] or set(pair) != names[ref].keys():
            raise ValueError("Schematic and pad net mismatch")
        records[ref] = (choices[ref], names[ref][pair[0]], names[ref][pair[1]])
    if records != {p.ref: (choices[p.ref], p.a, p.b) for p in task.parts}:
        raise ValueError("Fixture differs from verified circuit")
    return records


def warning_signature(folder):
    """Match severity, type, sheet and referenced objects, independent of locale and order."""
    drc = json.loads((folder / "scan.drc.json").read_bytes())
    erc = json.loads((folder / "scan.erc.json").read_bytes())
    records = []

    def add(origin, items):
        for item in items:
            objects = sorted(
                (i.get("uuid", ""), json.dumps(i.get("pos"), sort_keys=True))
                for i in item.get("items", [])
            )
            records.append(
                (origin, item["severity"], item["type"], bool(item.get("excluded")), objects)
            )

    add("physical", drc["violations"])
    for s in erc["sheets"]:
        add(s.get("uuid_path", "schematic"), s["violations"])
    return sha256(json.dumps(sorted(records)).encode()).hexdigest()


def inspect(bench, board: Path, choices):
    native_report = native(board, match_by_pins=True)
    physical = {k: native_report[k] for k in ("errors", "opens", "drc", "erc", "parity")}
    physical["clean_delta"] = (
        not physical["errors"]
        and not physical["opens"]
        and not physical["parity"]
        and all(physical[k] == bench.source[k] for k in ("drc", "erc"))
    )
    physical["warning_signature"] = warning_signature(board.parent)
    physical["protected"] = preserved_digest(bench.circuit, board)
    physical["devices"] = extract(bench, board, choices)
    return physical
