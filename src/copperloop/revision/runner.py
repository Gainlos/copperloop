"""One explicit decision on a single public T00 revision."""

import json
import sys
from pathlib import Path

from . import core, t00


def arguments(cmd):
    group = cmd.add_parser("revision", help="Review one routing change to a public T00 delivery")
    actions = group.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("stage", "Check and freeze the first draft and one candidate"),
        ("decide", "Recheck, select and export exactly one snapshot"),
        ("revert", "Restore an approved run's original to a fresh directory"),
    ):
        parser = actions.add_parser(name, help=help_text)
        if name != "revert":
            parser.add_argument("delivery", type=Path)
            parser.add_argument("design", type=Path, help="Candidate design.json")
            parser.add_argument("--kit", type=Path, help="Also validate the exported T00 kit")
        if name != "stage":
            parser.add_argument("run", type=Path)
            choice = parser.add_mutually_exclusive_group(required=True)
            choice.add_argument("--approve", metavar="SHA256", help="Reviewed proposal fingerprint")
            if name == "decide":
                choice.add_argument("--reject", action="store_true")
        else:
            parser.add_argument("--ttl-seconds", type=int, default=900)
        parser.add_argument("--out", type=Path, required=True, help="Fresh output directory")


def main(args):
    try:
        if args.action == "revert":
            record = core.revert(args.run, args.out, approval=args.approve)
        else:
            review = t00.review(args.delivery, args.design, kit_dir=args.kit)
            if args.action == "stage":
                record = core.stage(review, args.out, ttl_seconds=args.ttl_seconds)
            else:
                record = core.decide(review, args.run, args.out, approval=args.approve)
    except (OSError, RuntimeError, ValueError) as exc:
        code = str(exc) if isinstance(exc, core.RevisionError) else "input_or_preflight_error"
        print(json.dumps({"status": "error", "code": code}), file=sys.stderr)
        return 2
    print(json.dumps(record, sort_keys=True))
    return int(record["status"] in ("blocked", "expired", "rejected"))
