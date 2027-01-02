"""Reconstruct, test and export the nine-key panel."""

import json
from pathlib import Path

from ..engineering import review
from ..revision import core
from ..transferlab.contract import need
from . import archive, audit, decoder, firmware, matrix, study


def arguments(cmd):
    sub = cmd.add_parser("chord", help="Evaluate a two-layer nine-key controller").add_subparsers(
        dest="action", required=True
    )
    for name in ("check", "compile", "report", "drill", "export", "inspect", "verify"):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name in ("export", "verify", "inspect"):
            p.add_argument("pair", choices=[f"{u}{v}" for u, v in matrix.pairs()])
            p.add_argument("--arm", choices=study.ARMS, default="single")
        if name in ("report", "export", "drill"):
            p.add_argument("--out", type=Path, required=True)
        if name == "verify":
            p.add_argument("project", type=Path)


def run(a):
    if a.action == "drill":
        archive.pinned(a.archive)
        new = study.run(a.archive, a.out)
        return audit.assess(new, study.kit())["totals"]
    summary, data, items = archive.load(a.archive)
    if a.action == "compile":
        return firmware.verify([x["table"] for x in items[1].values()])
    if a.action in ("report", "export"):
        need(".." not in a.out.parts, "output")
        core._fresh(a.out, (a.archive.parent,))
    if a.action == "report":
        from .dashboard import render

        with a.out.open("x", encoding="utf-8") as f:
            f.write(render(summary, data, items))
    if a.action in ("check", "report"):
        return summary["totals"]
    key = a.pair + "-" + a.arm
    row = summary["outcomes"][key]
    layout = summary["designs"][row["board"]]
    if a.action == "inspect":
        return dict(outcome=row, layout=layout)
    project = archive.submission(summary, items, key)
    if a.action == "export":
        core._write_snapshot(a.out, project)
    files = review.files(a.out if a.action == "export" else a.project)
    need(decoder.read(files.get(decoder.FILE)) == items[1][key]["table"], "decoder_mismatch")
    need(files == project and review.fingerprint(files) == row["submission"], "delivery_changed")
    return dict(
        verified=True,
        sha256=row["submission"],
        native_rerun=False,
        files=len(project),
        cost=layout["cost"],
    )


def main(args):
    print(json.dumps(run(args), allow_nan=False, sort_keys=True))
    return 0
