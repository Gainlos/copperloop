"""Recover topology from pads and labels, then verify protected file content."""

import json
from math import dist

import sexpdata as sx

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubeco import layout as l
from ..leverboard import build as original
from ..leverboard import readback
from ..leverboard import runner as fixture
from ..netwindow import nodes
from ..revision import core
from ..transferlab.contract import need
from . import build

PORTS = ("R4.1", "R7.2", "R6.1")
AT = ((121.92, 55.88), (170.18, 86.36), (121.92, 86.36))
BOARD = "board.kicad_pcb"
SHEET = "board.kicad_sch"
FITTED = {key: name for name, keys in readback.PINS.items() for key in keys.split()}


def source(base, project):
    doc = fixture.load(base / "v89")
    return fixture.saved(doc, project, 2), doc["stock"]


def wiring(board):
    names = l.named(board, "net")
    need(
        len(names) == len(l.children(board, "net"))
        and {v[2] for k, v in names.items() if k} == set(readback.PINS),
        "net names",
    )
    sites = l.refs(board, "footprint")
    need(len(sites) == len(l.children(board, "footprint")) == 13, "footprints")
    pads = {}
    for ref, fp in sites.items():
        for pad in l.children(fp, "pad"):
            key = ref + "." + pad[1]
            net = l.get(pad, "net")
            need(
                key not in pads and net[1] in names and names[net[1]][2] == net[2],
                "duplicate or inconsistent pad",
            )
            pads[key] = net[2]
    need(
        pads.keys() == FITTED.keys()
        and all(pads[k] == v for k, v in FITTED.items() if k not in PORTS),
        "fixed pins",
    )
    return pads


def top_from_sheet(sheet):
    labels = l.children(sheet, "global_label")
    found = []
    for xy in AT:
        matches = [v for v in labels if tuple(l.get(v, "at")[1:3]) == xy]
        need(len(matches) == 1, "label count")
        found.append(matches[0][1])
    return tuple(found)


def retained(board, changed):
    table = l.named(board, "net")
    keep = []
    for row in board:
        if isinstance(row, list) and str(row[0]) in ("segment", "via"):
            k = l.get(row, "net")[1]
            need(k in table, "track net")
            if table[k][2] in changed:
                continue
        keep.append(row)
    return l.encoded(keep)


def fingerprint(pads):
    return digest(
        json.dumps(sorted([[name, *key.split(".")] for key, name in pads.items()])).encode()
    )


def pinout(top):
    return fingerprint({**FITTED, **dict(zip(PORTS, top, strict=True))})


def changed_nets(top):
    return sorted(
        {
            n
            for key, to in zip(PORTS, top, strict=True)
            if (old := FITTED[key]) != to
            for n in (old, to)
        }
    )


def protected(files, source, stock, design, top, changed):
    prior = original.project(source[BOARD], stock, design)
    for k in set(files) - {BOARD, SHEET}:
        need(files[k] == prior[k], "protected file")
    a = sx.loads(files[BOARD].decode())
    expected = sx.loads(prior[BOARD].decode())
    sites = l.refs(expected, "footprint")
    table = {v[2]: v[1] for v in l.children(expected, "net")}
    for key, to in zip(PORTS, top, strict=True):
        ref, k = key.split(".")
        pad = l.named(sites[ref], "pad")[k]
        l.get(pad, "net")[1:] = [table[to], to]
    need(retained(a, changed) == retained(expected, changed), "protected board")
    sheet = sx.loads(files[SHEET].decode())
    for node in l.children(sheet, "global_label"):
        place = tuple(l.get(node, "at")[1:3])
        if place in AT:
            node[1] = FITTED[PORTS[AT.index(place)]]
    need(sheet == sx.loads(prior[SHEET].decode()), "protected schematic")


def inspect(files, source, stock):
    need(set(files) == set(source), "file set")
    design, _ = readback.bill(files["bom.csv"], stock)
    board = sx.loads(files[BOARD].decode())
    pads = wiring(board)
    top = tuple(pads[k] for k in PORTS)
    nodes.validate(design, top)
    need(top == top_from_sheet(sx.loads(files[SHEET].decode())), "diagram vs pads")
    changed = changed_nets(top)
    protected(files, source, stock, design, top, changed)
    # A separate deterministic handoff check binds edited copper to the route actually issued.
    need(files == build.generate(source, stock, design, top), "generated route")
    marks, points = nodes.summarize(design, top)
    tracks = l.children(board, "segment")
    length = sum(dist(l.get(t, "start")[1:], l.get(t, "end")[1:]) for t in tracks)
    return dict(
        design=list(design),
        topology=list(top),
        changed=changed,
        mm=round(length, 3),
        segments=len(tracks),
        vias=len(l.children(board, "via")),
        pinout=fingerprint(pads),
        margins=marks,
        points=points,
        files=core._index(files),
    )


def native(reports, expected):
    need([r["version"] for r in reports] == ["9.0.8", "10.0.8"], "versions")
    stats = []
    for r in reports:
        need(
            r["refilled"] is True
            and not r["errors"]
            and not r["drc"]["error"]
            and not r["erc"]["error"]
            and r["parity"] == r["opens"] == 0
            and r["components"] == 13
            and r["connections"] == 34
            and r["pinout"] == expected
            and len(set(r["gerbers"])) == 9
            and r["excellon"] == 1,
            "native",
        )
        stats.append(
            dict(
                version=r["version"],
                errors=len(r["errors"]),
                opens=r["opens"],
                warnings=sum(sum(r[k]["warning"].values()) for k in ("drc", "erc")),
            )
        )
    return stats


def read(folder, source, stock, job):
    need(
        not folder.is_symlink()
        and {x.name for x in folder.iterdir()} == {"project", "native.json"},
        "layout",
    )
    rec = core._read_record(folder / "native.json")
    files = core._read_snapshot(folder / "project", rec["files"])
    check = inspect(files, source, stock)
    need(pin([check["topology"], check["design"]]) == pin(job), "assignment")
    native(rec["reports"], check["pinout"])
    return dict(check=check, reports=rec["reports"])
