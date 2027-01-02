"""Budgeted board inspection on a private, single-session MCP server."""

import asyncio
import json
from pathlib import Path

from ..receivers.spec import BOARDS
from .view import MODES


def arguments(cmd):
    group = cmd.add_parser("inspect", help="Run and replay tool-based receiver sessions")
    actions = group.add_subparsers(dest="action", required=True)
    for name, description in (
        ("serve", "Start a single external MCP session over stdio"),
        ("study", "Execute the four predeclared offline control policies"),
        ("audit", "Compare the study with the source projects and recorded physical evidence"),
        ("check", "Recompute the compact control archive offline"),
        ("report", "Write a standalone HTML tool trace explorer"),
    ):
        p = actions.add_parser(name, help=description)
        if name == "serve":
            p.add_argument("task", choices=BOARDS)
            p.add_argument("--view", choices=MODES, default="aliased")
        if name == "study":
            p.add_argument("--workers", choices=(1, 2), type=int, default=1)
        if name in ("serve", "study", "audit"):
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if name in ("audit", "check", "report"):
            p.add_argument("archive", type=Path)
        if name != "check":
            p.add_argument("--out", type=Path, required=True)


def main(args):
    if args.action == "serve":
        from .session import serve

        asyncio.run(serve(BOARDS[args.task], args.demos, args.view, args.out))
        return 0
    if args.action == "study":
        from .study import run

        return run(args.demos, args.out, args.workers)
    from .audit import audit, check

    result = (
        audit(args.demos, args.archive, args.out) if args.action == "audit" else check(args.archive)
    )
    if args.action == "report":
        from .report import render

        render(args.archive, args.out, result)
    print(json.dumps({k: v for k, v in result.items() if k != "trials"}))
    return int(not result["accepted"])
