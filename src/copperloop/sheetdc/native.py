"""Only the self-authored, bound seven files and listed interventions enter KiCad."""

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import sexpdata as sx

from ..blind.workorder import digest
from ..board import child, children, kicad, read_board
from ..docking import archive, contract
from ..transferlab.contract import need, uid
from .shapes import read

NAME = "dock.kicad_pcb"
CASES = ("direct", "far_high", "local_low", "single_return", "open")
A = (116.15, 86.75)
B = (116.15, 86.25)
OLD_HIGH = (A, (118.425, 86.75), (120.1625, 85.0125), (120.1625, 83.27))
OLD_LOW = (B, (117.1, 86.25), (118.3375, 85.0125), (118.3375, 83.27))
HIGH = (A, (124, 86.75), (125, 85.75), (125, 83.27))
LOW = (B, (115.2, 86.25), (115.2, 87.25), (116.15, 87.25))


def alter(root, old, new, net):
    for a, b in zip(old, old[1:], strict=False):
        (match,) = [
            s
            for s in children(root, "segment")
            if tuple(child(s, "start")[1:]) == a
            and tuple(child(s, "end")[1:]) == b
            and child(s, "net")[1] == net
        ]
        root.remove(match)
    for a, b in zip(new, new[1:], strict=False):
        key = uid("sheet", net, a, b)
        root.append(
            sx.loads(
                f'(segment (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (width 0.2) (layer "F.Cu") (net {net}) (uuid "{key}"))'
            )
        )


def change(data, case):
    need(case in CASES, "case")
    if case == "direct":
        return data
    root = sx.loads(data.decode())
    if case == "open":
        alter(root, ((125, 83.27), (120.1625, 83.27)), (), 4)
    if case == "far_high":
        alter(root, OLD_HIGH, HIGH, 4)
    if case == "local_low":
        alter(root, OLD_LOW, LOW, 1)
    if case == "single_return":
        (item,) = [v for v in children(root, "via") if child(v, "at")[1:] == [116.95, 83.27]]
        root.remove(item)
    return sx.dumps(root).encode()


def files(base, project):
    policy, previous = archive.load(base)
    need(archive.project(project, policy) == previous["readback"], "project")
    data = {}
    for row in policy["receipt"]["files"]:
        name = row["name"]
        content = (project / name).read_bytes()
        need(digest(content) == row["sha256"], "file")
        data[name] = content
    return data


def run(data):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, content in data.items():
            (root / name).write_bytes(content)
        version = kicad("version", cwd=root)
        need(version == "10.0.8", "kicad")
        kicad(
            "pcb",
            "drc",
            "--refill-zones",
            "--save-board",
            "--schematic-parity",
            "--format",
            "json",
            "-o",
            "drc.json",
            NAME,
            cwd=root,
        )
        d = json.loads((root / "drc.json").read_text())

        def kinds(sev):
            return dict(Counter(v["type"] for v in d["violations"] if v["severity"] == sev))

        board = read_board(root / NAME)
        native = dict(
            version=version,
            unconnected=len(d["unconnected_items"]),
            parity=len(d["schematic_parity"]),
            errors=kinds("error"),
            warnings=kinds("warning"),
            input=digest(data[NAME]),
            segments=len(children(board, "segment")),
            vias=len(children(board, "via")),
            zones=len(children(board, "zone")),
        )
        card = read(board)
        native["sheets"] = contract.pin({k: fingerprint(m) for k, m in card.metal.items()})
        return native, card


def fingerprint(metal):
    return dict(
        films={k: digest(v.normalize().wkb) for k, v in metal.films.items()},
        holes=[vars(h) for h in metal.holes],
        pads={k: digest(v.normalize().wkb) for k, v in metal.pads.items()},
    )
