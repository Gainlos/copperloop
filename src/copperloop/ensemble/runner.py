"""Shared decoder and routing quality tasks."""

import json
from pathlib import Path

from ..chord import decoder, firmware
from ..engineering import review
from ..revision import core
from ..transferlab.contract import need
from . import archive, audit, orders, study


def arguments(cmd):
    s = cmd.add_parser(
        "ensemble", help="Inspect simultaneous key groups and route budgets"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "report", "inspect", "export", "verify", "compile", "drill", "evidence"):
        p = s.add_parser(name)
        p.add_argument("archive", type=Path)
        if name in ("inspect", "export", "verify", "evidence"):
            p.add_argument(
                "key", choices=("M7", "M8") if name == "evidence" else sorted(orders.GROUPS)
            )
        if name in ("report", "export", "drill", "evidence"):
            p.add_argument("--out", type=Path, required=True)
        if name in ("export", "verify", "inspect"):
            p.add_argument("--arm", choices=orders.ARMS, default="shortlist")
        if name == "verify":
            p.add_argument("project", type=Path)


def run(a):
    root = a.archive
    if a.action == "drill":
        archive.pinned(root)
        data = study.run(root, a.out)
        return audit.grade(
            core._read_record(a.out / "setup.json"), core._read_record(a.out / "proofs.json"), data
        )["totals"]
    summary, pieces = archive.load(root)
    if a.action == "compile":
        tables = [
            decoder.read(archive.project(summary, pieces, k, arm)[decoder.FILE])
            for k, r in summary["records"].items()
            for arm, t in r["outcomes"].items()
            if t["status"] == "delivered"
        ]
        return firmware.verify(tables)
    if a.action in ("report", "export", "evidence"):
        need(".." not in a.out.parts, "output")
        core._fresh(a.out, (root.parent,))
    if a.action == "evidence":
        core._write_record(
            a.out, dict(groups=orders.pairs(a.key), certificate=pieces["proofs"][a.key])
        )
        return summary["records"][a.key]["certificate"]
    if a.action == "report":
        from .dashboard import render

        with a.out.open("x", encoding="utf-8") as dest:
            dest.write(render(summary))
    if a.action in ("report", "check"):
        return summary["totals"]
    case = summary["records"][a.key]
    if a.action == "inspect":
        trial = pieces["setup"]["orders"][a.key]["trials"][a.arm]
        return dict(
            groups=case["groups"],
            actions=case["actions"],
            exact=case["exact"],
            bound=case["bound"],
            certificate=case["certificate"],
            trial=trial,
            result=case["outcomes"][a.arm],
        )
    files = archive.project(summary, pieces, a.key, a.arm)
    if a.action == "export":
        core._write_snapshot(a.out, files)
    snapshot = review.files(a.project if a.action == "verify" else a.out)
    need(files == snapshot, "project_changed")
    return dict(
        verified=True,
        submission=review.fingerprint(files),
        native_rerun=False,
        cost=case["outcomes"][a.arm]["cost"],
    )


def main(args):
    print(json.dumps(run(args), allow_nan=False, sort_keys=True))
    return 0
