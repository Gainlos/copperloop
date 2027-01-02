"""A bounded editor for pinned source pairs. No untrusted text is sent to KiCad."""

import json
import re
from hashlib import sha256
from pathlib import Path

from sexpdata import dumps

from ..assembly.verify import _netlist
from ..board import child, children, read_board
from ..corpus.networks import copy_project
from ..functional.fixture import InvalidArtifact
from .brief import PROJECT, SOURCE

NODE = "Net-(U1-VBUS_SENSE)"
NETS = {"VIN": "+5V", "OUT": NODE, "GND": "GND"}
PADS = {("U1", "41"), ("R1", "2"), ("R2", "1"), ("C2", "1")}
PRICE_FIELDS = ("USD_per_1", "USD_per_1000")
MUTABLE = {"Value", "MPN", *PRICE_FIELDS}


def read_changes(task, source: Path):
    if source.is_symlink() or not source.is_file():
        raise InvalidArtifact("missing_or_linked_changes")
    with source.open("rb") as f:
        data = f.read(4097)
    if len(data) > 4096:
        raise InvalidArtifact("changes_too_large")

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise InvalidArtifact("duplicate_reference")
        return dict(pairs)

    try:
        changes = json.loads(data, object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise InvalidArtifact("invalid_changes_json") from exc
    if not isinstance(changes, dict) or not changes.keys() <= task.initial.keys():
        raise InvalidArtifact("outside_work_order")
    choices = task.initial | changes
    try:
        task.validate(choices)
    except ValueError as exc:
        raise InvalidArtifact("outside_catalogue") from exc
    return choices, sha256(data).hexdigest()


def prepare(root, dest):
    board, digest = copy_project(root, SOURCE, dest)
    if digest != PROJECT:
        raise ValueError("Pinned full StickHub project digest mismatch")
    return board


def _edit(text, ref, value):
    needle = f'\n\t\t(property "Reference" "{ref}"'
    if text.count(needle) != 1:
        raise ValueError("Target not unique in pinned project")
    start = text.index(needle)
    end = text.index("\n\t)\n", start)
    block = text[start:end]
    replacements = {
        "Value": value,
        "MPN": f"CL-TEST-{ref[0]}-{value}",
        **dict.fromkeys(PRICE_FIELDS, ""),
    }
    for field, new in replacements.items():
        pattern = rf'(\(property "{field}" ")[^"]*"'
        block, n = re.subn(pattern, lambda m, new=new: m[1] + new + '"', block)
        if n > 1 or (field == "Value" and not n):
            raise ValueError("Ambiguous source property")
    return text[:start] + block + text[end:]


def apply(task, board, choices):
    task.validate(choices)
    for path in (board, board.with_suffix(".kicad_sch")):
        original = path.read_bytes()
        text = original.decode("utf8")
        for ref, value in choices.items():
            if value != task.initial[ref]:
                text = _edit(text, ref, value)
        path.write_bytes(text.encode("utf8"))


def preserved_digest(task, board):
    """Protect every saved PCB element except the designated part metadata."""
    root = read_board(board)
    for fp in children(root, "footprint"):
        props = children(fp, "property")
        (ref,) = [p[2] for p in props if p[1] == "Reference"]
        if ref in task.initial:
            for prop in props:
                if prop[1] in MUTABLE:
                    prop[2] = "_"
    return sha256(dumps(root).encode()).hexdigest()


def recover(task, board, xml, choices):
    """Read actual PCB pins. Independently match each terminal to the schematic XML."""
    parts, pins = _netlist(xml)
    if {k for k, v in pins.items() if v == NODE} != PADS:
        raise ValueError("Schematic sense boundary changed")
    found = {}
    sense = set()
    for fp in children(read_board(board), "footprint"):
        props = {p[1]: p[2] for p in children(fp, "property")}
        ref = props["Reference"]
        lands = children(fp, "pad")
        for pad in lands:
            if children(pad, "net") and child(pad, "net")[1] == NODE:
                sense.add((ref, pad[1]))
        if ref not in task.initial:
            continue
        if ref in found or sorted(pad[1] for pad in lands) != ["1", "2"]:
            raise ValueError("Unexpected terminal count")
        # Preserve the original 0.1uF spelling for the unchanged 100 nF capacitor.
        label = choices[ref]
        if ref == "C2" and label == "100n":
            label = "0.1uF"
        if parts[ref] != (fp[1], props["Value"]) or props["Value"] != label:
            raise ValueError("Saved component differs from submitted part or schematic")
        pair = [child(p, "net")[1] for p in sorted(lands, key=lambda x: x[1])]
        if pair != [pins[ref, "1"], pins[ref, "2"]]:
            raise ValueError("Saved pin differs from schematic")
        found[ref] = pair
    if sense != PADS:
        raise ValueError("Physical sense boundary changed")
    nodes = {label: k for k, label in NETS.items()}
    records = {ref: (choices[ref], nodes[a], nodes[b]) for ref, (a, b) in found.items()}
    if records != {p.ref: (choices[p.ref], p.a, p.b) for p in task.parts}:
        raise ValueError("Unverified local connectivity")
    return records
