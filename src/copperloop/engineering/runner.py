"""Bounded, locally approved changes to the two development projects."""

import json
import sys
from pathlib import Path

from ..revision import core
from . import review


def arguments(cmd):
    actions = cmd.add_parser(
        "change", help="Review P01 rail and K01 indicator proposals"
    ).add_subparsers(dest="action", required=True)
    for name in ("propose", "stage", "decide", "revert", "exercise", "score", "check", "report"):
        p = actions.add_parser(name)
        if name in {"propose", "stage", "decide"}:
            p.add_argument("kit", type=Path, help="Pristine exported P01 or K01 folder")
        if name in {"stage", "decide"}:
            p.add_argument(
                "draft", type=Path, help="Submission directory, or the kit for the starter"
            )
            p.add_argument("proposal", type=Path, help="One submission directory")
        if name == "stage":
            p.add_argument("--ttl-seconds", type=int, default=900)
        if name in {"decide", "revert"}:
            p.add_argument("run", type=Path)
            choice = p.add_mutually_exclusive_group(required=True)
            choice.add_argument("--approve", metavar="SHA256")
            if name == "decide":
                choice.add_argument("--reject", action="store_true")
        if name == "exercise":
            p.add_argument("kits", type=Path, help="Parent folder of the P01 and K01 kits")
        if name == "score":
            p.add_argument("sessions", type=Path)
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if name in {"check", "report"}:
            p.add_argument("archive", type=Path)
        if name != "check":
            p.add_argument("--out", type=Path, required=True)


def run(args):
    if args.action == "exercise":
        from . import exercise

        return exercise.close(args.kits, args.out)["trials"]
    if args.action == "score":
        from . import native

        data = native.run(args.sessions, args.demos, args.out)
        return dict(records=len(data["records"]), closure=data["closure"])
    if args.action in {"check", "report"}:
        from . import audit

        data = audit.load(args.archive)
        if args.action == "report":
            audit.render(data, args.out)
        return data["totals"]
    if args.action == "propose":
        return review.propose(args.kit, args.out)
    if args.action == "revert":
        return core.revert(args.run, args.out, approval=args.approve)
    item = review.review(args.kit, args.draft, args.proposal)
    if args.action == "stage":
        return core.stage(item, args.out, ttl_seconds=args.ttl_seconds) | dict(
            first=item.before["issues"], candidate=item.after["issues"], changes=item.changes
        )
    return core.decide(item, args.run, args.out, approval=args.approve)


def main(args):
    try:
        result = run(args)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return int(
            isinstance(result, dict) and result.get("status") in ("blocked", "expired", "rejected")
        )
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, ArithmeticError) as exc:
        msg = str(exc)
        code = (
            msg
            if msg.isascii() and msg.isidentifier() and len(msg) < 64
            else "invalid_or_unavailable_input"
        )
        print(json.dumps(dict(status="error", code=code)), file=sys.stderr)
        return 2
