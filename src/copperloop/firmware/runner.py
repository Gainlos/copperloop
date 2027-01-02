"""Grade a front-end board together with a sampled RV32I controller."""

import json
from pathlib import Path

from . import spec


def arguments(cmd):
    group = cmd.add_parser(
        "firmware", help="Evaluate the D02 analog front end and sampled firmware together"
    )
    choices = group.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("export", "Write a public board and controller work order"),
        ("grade", "Run KiCad, ngspice and a bounded RV32I controller"),
        ("controls", "Compare four controllers and isolated faults on two analog designs"),
        ("audit", "Reproduce grades and events from a native run"),
        ("check", "Replay compact control inputs offline"),
        ("report", "Inspect sampled analog and digital traces in a local HTML file"),
    ):
        p = choices.add_parser(name, help=help_text)
        if name in ("export", "grade"):
            p.add_argument("task", choices=[spec.KEY])
        if name == "grade":
            p.add_argument("submission", type=Path)
        if name == "controls":
            p.add_argument("--workers", type=int, choices=(1, 2), default=1)
        if name in ("check", "audit", "report"):
            p.add_argument("archive", type=Path)
        if name != "check":
            p.add_argument("--out", type=Path, required=True)


def main(args):
    if args.action == "export":
        spec.export(args.out)
        return 0
    if args.action == "grade":
        from .grade import evaluate

        result = evaluate(args.submission, args.out)
        print(json.dumps({k: v for k, v in result.items() if k != "artifacts"}))
        return {"pass": 0, "runtime_error": 2}.get(result["status"], 1)
    if args.action == "controls":
        from .study import run

        return run(args.out, args.workers)
    from .audit import audit, check

    result = audit(args.archive, args.out) if args.action == "audit" else check(args.archive)
    if args.action == "report":
        from .report import render

        render(args.archive, args.out, result)
    print(json.dumps({k: v for k, v in result.items() if k != "trials"}))
    return int(not result["accepted"])
