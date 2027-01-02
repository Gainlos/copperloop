"""Inspect or repeat a portable search on the anonymous stock domain."""

import json
from pathlib import Path

from ..docking.contract import pin
from ..revision import core
from ..servicebench import policy, runner
from ..transferlab.contract import need
from . import audit, hub, instrument, transfer


def arguments(cmd):
    sub = cmd.add_parser(
        "blindprobe", help="Run anonymous ordinal search on the stock domain"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "run", "export", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "inspect":
            p.add_argument("order", choices=list(policy.SELECTED))
            p.add_argument("arm", choices=instrument.ARMS)
            p.add_argument("--batch", type=int, choices=(1, 2), default=1)
        if action == "export":
            p.add_argument("project", type=Path)
        if action in ("run", "export"):
            p.add_argument("--out", type=Path, required=True)
        if action == "run":
            p.add_argument("--reverse", action="store_true")
        if action == "compare":
            p.add_argument("first", type=Path)
            p.add_argument("second", type=Path)


def main(a):
    summary, grades, record = audit.load(a.archive)
    result = summary
    if a.action == "inspect":
        key = a.order + "-" + a.arm
        result = dict(
            score=grades[a.batch - 1][key], session=record["batches"][a.batch - 1]["sessions"][key]
        )
    if a.action == "export":
        core._fresh(a.out, (a.archive.parent, a.project))
        prior = runner.load(a.archive.parent / "v85")[1]
        source = core._read_snapshot(a.project, prior["summary"]["files"])
        audit.assemble(source, record["native"], a.out)
        result = dict(projects=summary["projects"], fresh_native=False)
    if a.action == "run":
        core._fresh(a.out, (a.archive.parent,))
        batch = transfer.run(audit.protocol(a.archive), a.out, hub.meter, reverse=a.reverse)
        result = dict(
            issues=sum("issue" in s for s in batch["sessions"].values()),
            sessions=len(batch["sessions"]),
        )
    if a.action == "compare":
        fresh = [core._read_record(f / "trial.json") for f in (a.first, a.second)]
        observed, scores, _ = audit.validate(a.archive, fresh, record["native"])
        result = dict(
            same=pin(scores) == pin(grades) and pin(observed) == pin(summary), summary=observed
        )
    need(result, "output")
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
