"""Repeat the isolated study or inspect one minimum-change decision."""

import json
from pathlib import Path

from ..pool.catalog import CACHE
from ..revision import core
from ..transferlab.contract import need
from . import archive, contract, study


def arguments(cmd):
    sub = cmd.add_parser(
        "reprobe", help="Measure minimal change after replacing a sampling probe"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "inspect", "screen", "compare", "report"):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name == "inspect":
            p.add_argument("order")
            p.add_argument("--arm", choices=contract.ARMS, default="joint")
        if name in ("screen", "report"):
            p.add_argument("--out", type=Path, required=True)
        if name == "screen":
            p.add_argument("--guest", required=True)
            p.add_argument("--image", required=True)
            p.add_argument("--cache", default=CACHE, type=Path)
        if name == "compare":
            p.add_argument("batches", nargs=2, type=Path)


def run(args):
    folder = args.archive
    if args.action == "screen":
        archive.pinned(folder)
        data = study.run(folder, args.cache, args.image, args.guest, args.out)
        return dict(
            decisions=len(data["decisions"]),
            assemblies=len(data["assemblies"]),
            complete=not any("issue" in item for item in data["decisions"].values())
            and all("board" in item["measurement"] for item in data["assemblies"].values()),
        )
    if args.action == "compare":
        left, right = args.batches
        need(left.resolve() != right.resolve(), "distinct_runs")
        return archive.compare(
            folder, *(core._read_record(f / "measurements.json") for f in args.batches)
        )["totals"]
    data = archive.load(folder)
    if args.action == "inspect":
        key = args.order
        need(key in data["orders"], "unknown_order")
        return dict(
            order=data["orders"][key],
            bounds=data["bounds"]["tasks"][key],
            arm=args.arm,
            decision=data["rows"][key][args.arm],
        )
    if args.action == "report":
        from .dashboard import render

        page = render(data)
        core._fresh(args.out, (folder.parent,))
        with args.out.open("x", encoding="utf-8") as f:
            f.write(page)
    return data["totals"]


def main(args):
    result = run(args)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result.get("complete", True) else 2
