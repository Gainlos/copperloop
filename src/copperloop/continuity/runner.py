"""One writer per session. Keep the accepted head outside the service directory."""

import json
from pathlib import Path

from ..pool.catalog import CACHE
from ..studio import host, ledger
from . import exercise, journal, process, verification


def arguments(cmd):
    sub = cmd.add_parser(
        "recover", help="Use a recoverable, locally journaled MCP session"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "exercise", "new", "serve", "call", "status", "project"):
        p = sub.add_parser(name)
        if name in {"check", "exercise", "new"}:
            p.add_argument("archive", type=Path)
            if name != "check":
                p.add_argument("--cache", type=Path, default=CACHE)
        else:
            p.add_argument("root", type=Path)
            p.add_argument("--session", required=True, help="Initial host session fingerprint")
        if name == "exercise":
            p.add_argument("--image", required=True)
        if name == "new":
            p.add_argument("--initial", type=Path)
        if name in {"status", "project"}:
            p.add_argument("--head", required=True, help="Last externally verified receipt head")
        if name == "call":
            p.add_argument("request", type=Path)
        if name in {"project", "new", "exercise"}:
            p.add_argument("--out", type=Path, required=True)


def run(args):
    if args.action == "check":
        return verification.load(args.archive)["totals"]
    if args.action == "exercise":
        data = exercise.run(args.archive, args.cache, args.image, args.out)
        return verification.summarize(args.archive, data)["totals"]
    if args.action == "new":
        base, first = host.inputs(args.archive, args.cache, args.initial)
        return journal.initialize(
            args.out,
            base.snapshot[base.paths["pcb"]],
            (args.archive / "BRIEF.md").read_bytes(),
            first,
            (args.archive, args.cache),
        )
    if args.action == "call":
        request = ledger.request(ledger.load(args.request))
        return journal.dispatch(args.root, args.session, request)
    if args.action == "status":
        return journal.status(args.root, args.session, args.head)
    return journal.seal(args.root, args.session, args.head, args.out, (CACHE,))


def main(args):
    if args.action == "serve":
        process.serve(args.root, args.session)
        return 0
    try:
        result = run(args)
    except (
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        raise ValueError("malformed_recovery_input") from exc
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 1 if "error" in result else 0
