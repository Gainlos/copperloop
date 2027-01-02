"""Read frozen, public evidence. No provider, tools, or KiCad required."""

import json
from pathlib import Path

from ..revision import core
from . import index


def arguments(cmd):
    sub = cmd.add_parser(
        "evidence", help="Inspect model trials, repeatability and independent audits"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "report", "session"):
        p = sub.add_parser(name)
        p.add_argument("root", type=Path)
        if name == "report":
            p.add_argument("--out", type=Path, required=True)
        if name == "session":
            p.add_argument("id")


def run(args):
    result = index.load(args.root)
    if args.action == "session":
        return index.detail(result, args.id)
    if args.action == "report":
        from . import page

        core._fresh(args.out, (args.root,))
        text = page.render(result)
        with args.out.open("x", encoding="utf-8") as f:
            f.write(text)
    return index.totals(result)


def main(args):
    try:
        record = run(args)
    except (
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("invalid_evidence") from exc
    print(json.dumps(record, sort_keys=True, allow_nan=False))
    return 0
