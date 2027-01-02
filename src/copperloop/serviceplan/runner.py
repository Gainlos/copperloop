"""Run a local stock service, inspect decision traces and compare fresh batches."""

import json
from pathlib import Path

from ..docking.contract import pin
from ..revision import core
from ..servicebench import policy, runner
from ..transferlab.contract import need
from . import audit, study


def arguments(cmd):
    sub = cmd.add_parser(
        "serviceplan", help="Compare bounded MCP service decisions"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "report", "serve", "grade", "run", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("serve", "grade", "run"):
            p.add_argument("project", type=Path)
        if action in ("inspect", "serve", "grade"):
            p.add_argument("order", choices=list(policy.SELECTED))
        if action == "grade":
            p.add_argument("submission", type=Path)
        if action in ("report", "run", "serve"):
            p.add_argument("--out", required=True, type=Path)
        if action == "inspect":
            p.add_argument("arm", choices=study.ARMS)
            p.add_argument("--batch", type=int, choices=(1, 2), default=1)
        if action == "run":
            p.add_argument("--reverse", action="store_true")
        if action == "compare":
            for key in ("first", "second", "native"):
                p.add_argument(key, type=Path)


def run(a):
    if hasattr(a, "out"):
        need(".." not in a.out.parts, "destination")
    spec = audit.protocol(a.archive)
    if a.action == "run":
        data = study.execute(a.archive, spec["guest"], a.project, a.out, reverse=a.reverse)
        return dict(
            count=len(data["sessions"]), issues=sum("issue" in s for s in data["sessions"].values())
        )
    if a.action in ("serve", "grade"):
        from . import tools

        tasks, prior = runner.load(a.archive.parent / "v85")
        files = core._read_snapshot(a.project, prior["summary"]["files"])
        if a.action == "serve":
            core._fresh(a.out, (a.archive.parent, a.project))
            a.out.mkdir(parents=True)
            tools.Desk(files, a.order, a.out).run(transport="stdio")
            return None
        return tools.evaluate(files, a.submission, a.order, tasks["tasks"][a.order])
    summary, grades, record = audit.load(a.archive)
    if a.action == "inspect":
        k = a.order + "-" + a.arm
        return dict(
            result=grades[a.batch - 1][k], session=record["batches"][a.batch - 1]["sessions"][k]
        )
    if a.action == "compare":
        fresh = dict(
            batches=[core._read_record(f / "trial.json") for f in (a.first, a.second)],
            native={p.stem: core._read_record(p) for p in a.native.glob("*.json")},
        )
        observed, _ = audit.validate(a.archive, fresh)
        return dict(
            same=pin(observed) == pin(summary) and pin(fresh["native"]) == pin(record["native"]),
            summary=observed,
        )
    if a.action == "report":
        from .view import render

        core._fresh(a.out, (a.archive.parent,))
        html = render(summary, grades, record)
        with a.out.open("x", encoding="utf8") as f:
            f.write(html)
    return summary


def main(a):
    result = run(a)
    if result is None:
        return 0
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    if a.action == "grade" and not result["result"]["ok"]:
        return 2
    return 0
