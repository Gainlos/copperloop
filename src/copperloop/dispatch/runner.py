"""Confirm a complete archived station draft before exporting a new local test copy."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..engineering import review
from ..revision import core
from ..transferlab.contract import need
from . import archive, package, study
from . import contract as c


def arguments(cmd):
    sub = cmd.add_parser(
        "dispatch", help="Compare information policies for station-specific deliveries"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "report", "inspect", "export", "verify", "screen", "compare"):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name in ("inspect", "export", "verify"):
            p.add_argument("world", choices=sorted(c.roster()))
            p.add_argument("--arm", choices=c.ARMS, default="adaptive")
        if name == "verify":
            p.add_argument("delivery", type=Path)
        if name in ("screen", "report", "export"):
            p.add_argument("--out", required=True, type=Path)
        if name == "screen":
            p.add_argument("--guest", required=True)
            p.add_argument("--image", required=True)
        if name == "compare":
            p.add_argument("runs", nargs=2, type=Path)


def authorized(row, trial):
    need(
        row["status"] == "confirmed" and row["chosen"] != "review" and row["submitted"],
        "no_supported_draft",
    )
    files = package.emit(trial["submission"]["variants"])
    need(review.fingerprint(files) == row["submitted"], "draft_change")
    return files


def inspect_copy(row, trial, files):
    expected = authorized(row, trial)
    items = package.inspect(files)
    need(files == expected and items == trial["submission"]["variants"], "wrong_delivery")
    manifest = parse(files[package.INDEX])
    return dict(
        draft=row["submitted"],
        stations=[{"key": x["station"], "part": x["part_number"]} for x in manifest["assemblies"]],
        files=len(files),
        local_test_copy=True,
        new_native_runs=0,
    )


def run(args):
    folder = args.archive
    if args.action == "screen":
        archive.pinned(folder)
        data = study.run(folder, args.image, args.guest, args.out)
        return dict(decisions=len(data["decisions"]), drafts=len(data["drafts"]), paired=False)
    if args.action == "compare":
        need(args.runs[0].resolve() != args.runs[1].resolve(), "distinct_batches")
        return archive.compare(
            folder, *(core._read_record(p / "measurements.json") for p in args.runs)
        )["totals"]
    data, record = archive.load(folder)
    if args.action == "check":
        return data["totals"]
    if args.action == "report":
        from .dashboard import render

        core._fresh(args.out, (folder.parent,))
        need(".." not in args.out.parts, "output")
        page = render(data, record)
        with args.out.open("x", encoding="utf-8") as dest:
            dest.write(page)
        return data["totals"]
    key = args.world + "-" + args.arm
    row = data["rows"][args.arm][args.world]
    trial = record["decisions"][key]
    if args.action == "inspect":
        return dict(world=data["worlds"][args.world], assessment=row, session=trial)
    if args.action == "verify":
        return inspect_copy(row, trial, review.files(args.delivery))
    need(data["totals"]["calibrated"], "calibration")
    files = authorized(row, trial)
    core._fresh(args.out, (folder.parent,))
    need(".." not in args.out.parts, "output")
    core._write_snapshot(args.out, files)
    return inspect_copy(row, trial, review.files(args.out))


def main(args):
    reply = run(args)
    print(json.dumps(reply, sort_keys=True, allow_nan=False))
    return 0 if reply.get("calibrated", True) else 2
