"""Open netlist and layout design from a bounded two-port specification."""

import json
from pathlib import Path

from ..stress.brief import STRESS
from .contract import TASKS, export

BRIEFS = {**TASKS, STRESS.key: STRESS}


def arguments(cmd):
    group = cmd.add_parser(
        "design", help="Synthesize and verify passive two-port boards from requirements"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for name, description in [
        ("list", "Show electrical requirements"),
        ("export", "Write a public design brief and blank submission"),
        ("grade", "Compile a single design and run native verification"),
        ("census", "Enumerate all eligible circuits up to three parts for the D05 stress test"),
        ("controls", "Execute the matched development controls and negative cases"),
        ("audit", "Rebuild grades from stored native control outputs"),
        ("check", "Check the compact development archive offline"),
    ]:
        p = actions.add_parser(name, help=description)
        if name in ("export", "grade"):
            p.add_argument("task", choices=BRIEFS)
        if name == "grade":
            p.add_argument("design", type=Path)
        if name in ("controls", "audit", "check"):
            p.add_argument("--suite", choices=("original", "stress"), default="original")
        if name == "controls":
            p.add_argument("--workers", type=int, choices=(1, 2), default=1)
        if name in ("audit", "check"):
            p.add_argument("archive", type=Path)
        if name not in ("list", "check"):
            p.add_argument("--out", type=Path, required=True)


def main(args):
    if args.action == "list":
        for k, t in BRIEFS.items():
            print(k, t.brief)
        return 0
    if args.action == "export":
        export(BRIEFS[args.task], args.out)
        return 0
    if args.action == "grade":
        from .grade import evaluate

        report = evaluate(BRIEFS[args.task], args.design, args.out)
        print(
            json.dumps({k: report.get(k) for k in ("task", "status", "gates", "reason", "quality")})
        )
        return {"pass": 0, "runtime_error": 2}.get(report["status"], 1)
    if args.action == "census":
        from ..functional.grade import write_json
        from ..stress.study import enumerate_all

        result = enumerate_all()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.out, result)
        for size in result["sizes"]:
            print(size["parts"], size["counts"])
        return 0
    if args.action == "controls":
        if args.suite == "stress":
            from ..stress.study import run
        else:
            from .controls import run
        return run(args.out, args.workers)
    if args.suite == "stress":
        from ..stress.audit import check
        from ..stress.audit import verify as audit
    else:
        from .audit import audit, check

    result = audit(args.archive, args.out) if args.action == "audit" else check(args.archive)
    print(json.dumps({k: v for k, v in result.items() if k not in ("trials", "results")}))
    return int(not result["accepted"])
