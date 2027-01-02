"""Manage local MCP sessions, repeat frozen batches or verify existing results."""

import json
from pathlib import Path

from ..docking import contract
from ..revision import core
from ..rewire import order
from ..sheetdc import native
from ..transferlab.contract import need
from . import audit, study


def arguments(cmd):
    sub = cmd.add_parser("wirelab", help="Operate a measured one-wire repair desk").add_subparsers(
        dest="action", required=True
    )
    for action in ("check", "inspect", "serve", "grade", "run", "compare", "report"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("run", "grade", "serve"):
            p.add_argument("project", type=Path)
        if action in ("serve", "grade", "inspect"):
            p.add_argument("order", choices=list(order.ORDERS))
        if action in ("serve", "grade", "run", "report"):
            p.add_argument("--out", type=Path, required=True)
        if action == "run":
            p.add_argument("--reverse", action="store_true")
        if action == "grade":
            p.add_argument("submission", type=Path)
        if action == "inspect":
            p.add_argument("arm", choices=study.ARMS)
            p.add_argument("--batch", type=int, choices=(1, 2), default=1)
        if action == "compare":
            p.add_argument("first", type=Path)
            p.add_argument("second", type=Path)


def run(a):
    value = audit.load(a.archive)
    if a.action == "check":
        return value["summary"]
    if a.action == "inspect":
        return value["batches"][a.batch - 1]["sessions"][a.order + "-" + a.arm]
    if a.action == "compare":
        summary = audit.compare(
            [audit.read(root) for root in (a.first, a.second)], audit.prior(a.archive)
        )
        return dict(
            same=contract.pin(summary) == contract.pin(value["summary"]),
            adopted=False,
            summary=summary,
        )
    need(".." not in a.out.parts, "destination")
    if a.action == "report":
        from .view import render

        core._fresh(a.out, (a.archive.parent,))
        with a.out.open("x", encoding="utf8") as f:
            f.write(render(value))
        return value["summary"]
    from importlib.util import find_spec

    need(find_spec("scipy") is not None, "install copperloop[instruments] first")
    if a.action == "run":
        raw = study.execute(
            a.archive, audit.pinned(a.archive)["guest"], a.project, a.out, reverse=a.reverse
        )
        return audit.summarize(raw, audit.prior(a.archive))
    from . import tools

    base = native.files(a.archive.parent / "v72", a.project)
    if a.action == "serve":
        core._fresh(a.out, (a.archive.parent, a.project))
        a.out.mkdir(parents=True)
        tools.Desk(base, a.order, a.out).run(transport="stdio")
        return None
    core._fresh(a.out, (a.archive.parent, a.project, a.submission))
    report = tools.evaluate(base, a.submission, a.order)
    core._write_record(a.out, report)
    return report["inspection"]["result"]


def main(args):
    result = run(args)
    if result is None:
        return 0
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    if args.action == "grade" and not result["correct"]:
        return 2
    return 0
