"""Cross-calibrate whole cells against a conforming copper domain."""

import json
from pathlib import Path

from ..docking import contract
from ..revision import core
from ..sheetdc import audit as cells
from ..sheetdc import native
from ..transferlab.contract import need
from . import audit, calibration, dock


def arguments(cmd):
    sub = cmd.add_parser(
        "sheetfem", help="Cross-check narrow copper, holes and pickups"
    ).add_subparsers(dest="action", required=True)
    for key in ("check", "report", "replay", "calibrate"):
        p = sub.add_parser(key)
        p.add_argument("archive", type=Path)
        if key == "replay":
            p.add_argument("project", type=Path)
        if key != "check":
            p.add_argument("--out", type=Path, required=True)


def run(args):
    record = audit.load(args.archive)
    if args.action == "check":
        return record["summary"]
    need(".." not in args.out.parts, "destination")
    protected = [args.archive.parent]
    if args.action == "replay":
        protected.append(args.project)
    core._fresh(args.out, protected)
    if args.action == "report":
        from .view import render

        with args.out.open("x", encoding="utf8") as f:
            f.write(render(record))
        return record["summary"]
    from importlib.util import find_spec

    need(find_spec("scipy") is not None, "install copperloop[instruments] first")
    args.out.mkdir(parents=True)
    rows = [calibration.check_one(*s) for s in calibration.schedule()]
    core._write_record(args.out / "calibration.json", dict(rows=rows))
    if args.action == "calibrate":
        return dict(
            summary=calibration.summarize(rows),
            identical=contract.pin(rows) == contract.pin(record["trial"]["calibration"]),
        )
    files = native.files(args.archive.parent / "v72", args.project)
    cache = {}
    cases = []
    for key in native.CASES:
        row = dock.sample(files, key, cache)
        core._write_record(args.out / (key + ".json"), row)
        cases.append(row)
    trial = dict(boards=dict(cases=cases, cache=cache), calibration=rows)
    core._write_record(args.out / "raw.json", trial)
    value = audit.aggregate(trial, cells.load(args.archive.parent / "v76"))
    return dict(
        summary=value,
        identical=contract.pin(trial) == contract.pin(record["trial"]),
        same_measures=contract.pin(value) == contract.pin(record["summary"]),
        adopted=False,
    )


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
