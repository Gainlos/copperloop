"""Re-examine controls, the physical change and derived sensitivity separately."""

import json
from pathlib import Path

from ..docking import contract
from ..revision import core
from ..transferlab.contract import need
from . import archive, bias


def arguments(cmd):
    sub = cmd.add_parser("dockeco", help="Recheck a catalogue-selected part change").add_subparsers(
        dest="action", required=True
    )
    for key in ("check", "report", "inspect", "verify", "compare", "bias"):
        p = sub.add_parser(key)
        p.add_argument("archive", type=Path)
        if key == "report":
            p.add_argument("--out", type=Path, required=True)
        if key == "inspect":
            p.add_argument("--batch", type=int, choices=[1, 2], required=True)
        if key == "verify":
            p.add_argument("original", type=Path)
            p.add_argument("modified", type=Path)
        if key == "compare":
            p.add_argument("first", type=Path)
            p.add_argument("second", type=Path)
        if key == "bias":
            p.add_argument("--compare", type=Path)


def run(a):
    policy, base, stamp = archive.pinned(a.archive)
    if a.action == "verify":
        return archive.verify(a.original, a.modified, policy, base, stamp)
    data = archive.load(a.archive)
    if a.action == "inspect":
        return data["batches"][a.batch - 1]
    if a.action == "compare":
        result = archive.summary(
            [archive.batch(a.archive, x) for x in (a.first, a.second)], a.archive
        )
        return dict(
            summary=result,
            adopted=False,
            same_assessment=contract.pin(data["summary"]) == contract.pin(result),
        )
    if a.action == "bias":
        curves = data["curves"]
        if a.compare:
            need(a.compare.stat().st_size < 16384, "bias_size")
            curves = core._read_record(a.compare)
        return dict(
            estimates=bias.sensitivity(curves),
            unchanged=contract.pin(curves) == contract.pin(data["curves"]),
            adopted=False,
        )
    if a.action == "report":
        from .dashboard import render

        need(".." not in a.out.parts, "new_path")
        core._fresh(a.out, (a.archive,))
        with a.out.open("x", encoding="utf8") as out:
            out.write(render(policy, data))
    return data["summary"]


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
