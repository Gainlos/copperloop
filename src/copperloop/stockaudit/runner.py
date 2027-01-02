"""Recompute full-domain ranks and expand any one stock decision."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..netsearch import runner as prior
from ..netwindow import runner as window
from ..revision import core
from ..transferlab.contract import need
from . import catalog, compute, diagnosis, replay

LOCK = "c3e0ccac7d520b5b89f48e3b1ae7450ca8806a8e15cac122f66119671182e823"


def protocol(folder):
    return dict(
        plan=digest((folder / "PLAN.md").read_bytes()),
        prior=prior.LOCK,
        code={
            m.__name__: digest(Path(m.__file__).read_bytes())
            for m in (catalog, compute, diagnosis, replay)
        },
        choices=pin(catalog.CHOICES),
        ranks=pin(catalog.rank()),
    )


def load(folder):
    doc = core._read_record(folder / "study.json")
    need(pin(doc) == LOCK and doc["protocol"] == protocol(folder), "study")
    out = []
    for file in ("profiles", "direct"):
        path = folder / (file + ".json.gz")
        need(not path.is_symlink() and path.stat().st_size < 1200000, "path")
        buf = path.read_bytes()
        need(digest(buf) == doc[file], "digest")
        out.append(parse(gzip.decompress(buf)))
    return doc, *out


def check(folder, repeat=False):
    doc, profiles, proof = load(folder)
    table = window.load(folder.parent / "v104")[1]
    _, previous = prior.load(folder.parent / "v106")
    if repeat:
        need(pin(catalog.census()) == pin(profiles), "screens")
    totals, data = compute.analyze(profiles, table)
    risk = diagnosis.risks(profiles, table, data)
    need(pin(totals) == pin(doc["summary"]) and pin(risk) == pin(doc["risk"]), "totals")
    need(replay.exceptions(data) == proof["cases"], "boundary")
    if repeat:
        need(pin(replay.confirm(profiles, data, table, previous)) == pin(proof), "client")
    return dict(
        program_runs=proof["count"],
        reran=repeat,
        inventory=catalog.inv.SIZE,
        screen=risk["prefix"],
        outcomes={k: v["all"]["outcomes"] for k, v in totals["groups"].items()},
    )


def trace(folder, index, arm):
    doc, profiles, _ = load(folder)
    stock = catalog.inv.decode(index)
    table = window.load(folder.parent / "v104")[1]
    totals, data = compute.analyze(profiles, table)
    need(pin(totals) == pin(doc["summary"]), "totals")
    row = data[arm][index]
    detail = replay.expand(index, arm, row, profiles)
    grade = None
    if row[0] >= 0:
        top, d = catalog.CHOICES[row[0]]
        marks, where = catalog.inv.nodes.summarize(d, top)
        grade = dict(margins=marks, worst=where, violations=diagnosis.corners(top, d))
    return dict(
        stock=stock,
        status=compute.LABELS[row[3]],
        cost=int(row[1]),
        grade=grade,
        cumulative_solutions=catalog.inv.brute(index, catalog.inv.lookup(table)),
        **detail,
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "stockaudit", help="Inspect screening errors across every allowed inventory"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "repeat", "inspect"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("index", type=int)
            p.add_argument("arm", choices=catalog.ARMS)


def main(a):
    result = (
        trace(a.folder, a.index, a.arm)
        if a.action == "inspect"
        else check(a.folder, a.action == "repeat")
    )
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
