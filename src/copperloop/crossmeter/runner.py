"""Verify the census, rerun policies and inspect a single anonymous repair."""

import json
from pathlib import Path

from ..blindprobe import instrument, transfer
from ..docking.contract import pin
from ..leverboard import runner as board
from ..revision import core
from ..transferlab.contract import need
from . import analysis, archive, receipts, study


def arguments(cmd):
    sub = cmd.add_parser(
        "crossmeter", help="Evaluate portable searches on the lever fixture"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "report", "census", "run", "compare", "native", "export"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("inspect", "export"):
            p.add_argument("key", choices=study.KEYS, metavar="L000..L511")
            p.add_argument("arm", choices=instrument.ARMS)
        if action == "export":
            p.add_argument("source", type=Path)
        if action in ("report", "run", "export"):
            p.add_argument("--out", type=Path, required=True)
        if action == "run":
            p.add_argument("--reverse", action="store_true")
        if action == "compare":
            p.add_argument("first", type=Path)
            p.add_argument("second", type=Path)
        if action == "native":
            p.add_argument("shards", type=Path, nargs=3)


def run(a):
    folder = a.archive
    spec = archive.spec(folder)
    if hasattr(a, "out"):
        need(".." not in a.out.parts, "path")
        core._fresh(a.out, (folder.parent,))
    if a.action == "run":
        batch = transfer.run(spec, a.out, study.meter, reverse=a.reverse)
        return dict(
            sessions=len(batch["sessions"]),
            issues=sum("issue" in s for s in batch["sessions"].values()),
        )
    summary, scores, record = archive.load(folder)
    if a.action == "check":
        return summary
    if a.action == "census":
        need(pin(study.census()) == pin(record["grid"]), "different policies")
        return dict(same=True, decisions=2048)
    if a.action == "report":
        from .view import render

        with a.out.open("x", encoding="utf8") as stream:
            stream.write(render(summary, scores, record["grid"]))
        return summary
    if a.action == "native":
        measured = receipts.inspect(folder.parent, a.shards)
        need(pin(measured) == pin(record["native"]), "different native results")
        return dict(same=True, targets=len(measured))
    if a.action == "compare":
        observed = [core._read_record(p / "trial.json") for p in (a.first, a.second)]
        return analysis.compare(spec, observed, record["grid"])
    score = scores[a.key][a.arm]
    if a.action == "export":
        core._fresh(a.out, (a.source,))
        need(score["decision"] is not None, "unresolved")
        base = board.load(folder.parent / "v89")
        return receipts.export(base, record["native"], score["decision"], a.source, a.out)
    return dict(score=score, steps=analysis.steps(a.key, record["grid"][a.key][a.arm]))


def main(a):
    print(json.dumps(run(a), sort_keys=True, allow_nan=False))
    return 0
