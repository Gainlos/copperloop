import json
from pathlib import Path

from . import plan


def arguments(cmd):
    group = cmd.add_parser("experiment", help="Plan or audit matched receiver jobs offline")
    sub = group.add_subparsers(dest="action", required=True)
    p = sub.add_parser("plan", help="Freeze a public-only repeated trial schedule")
    p.add_argument("bundle", type=Path)
    p.add_argument("--actors", type=Path, required=True)
    p.add_argument("--verifier-image", required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--out", type=Path, required=True)
    a = sub.add_parser("audit", help="Validate native Harbor jobs and recompute paired results")
    a.add_argument("plan", type=Path)
    a.add_argument("bundle", type=Path)
    a.add_argument("jobs", type=Path)
    a.add_argument("--out", type=Path, required=True)
    r = sub.add_parser(
        "readback", help="Audit participant self-checks against separate native grades"
    )
    r.add_argument("plan", type=Path)
    r.add_argument("bundle", type=Path)
    r.add_argument("jobs", type=Path)
    r.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("check-readback", help="Reconstruct a recorded self-check study")
    c.add_argument("archive", type=Path)
    c = sub.add_parser("check", help="Recompute the recorded comparison, without Harbor")
    c.add_argument("archive", type=Path)


def main(args):
    try:
        if args.action == "plan":
            result = plan.create(
                args.bundle, args.verifier_image, args.actors, args.repeats, args.out
            )
        elif args.action in ("readback", "check-readback"):
            from . import readback

            report = (
                readback.check(args.archive)
                if args.action == "check-readback"
                else readback.generate(args.plan, args.bundle, args.jobs, args.out)
            )
            result = {k: v for k, v in report.items() if k != "sessions"}
        else:
            from . import archive

            if args.action == "audit":
                result = archive.compile_jobs(args.plan, args.bundle, args.jobs, args.out)
            else:
                result = archive.check(args.archive)
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        OverflowError,
        UnicodeError,
        RecursionError,
    ) as exc:
        raise ValueError("Invalid experiment input") from exc
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0
