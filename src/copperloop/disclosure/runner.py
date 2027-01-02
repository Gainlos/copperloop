"""Compare the diagnostic coverage of already-graded submissions."""

import json
from pathlib import Path

from . import audit


def arguments(cmd):
    sub = cmd.add_parser(
        "disclosure", help="Audit explicit public examiner states and omissions"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "compare"):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name == "compare":
            p.add_argument("batch", type=Path)


def main(args):
    data = audit.read(args.archive)["summary"]
    if args.action == "compare":
        fresh = audit.batch(args.batch, args.archive)["summary"]
        data = dict(summary=fresh, adopted=False, same_assessment=fresh == data)
    print(json.dumps(data, sort_keys=True, allow_nan=False))
    return 0
