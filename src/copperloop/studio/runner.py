"""Local stdio and CLI transports share the same resumable dialogue."""

import json
from pathlib import Path

from ..pool.catalog import CACHE
from . import host, ledger, probe


def arguments(cmd):
    group = cmd.add_parser(
        "studio", help="Inspect, revise and approve an editable PWM port"
    ).add_subparsers(dest="action", required=True)
    for action in (
        "plan",
        "exercise",
        "check",
        "new",
        "status",
        "call",
        "serve",
        "stage",
        "decide",
        "revert",
    ):
        p = group.add_parser(action)
        if action in ("exercise", "check"):
            p.add_argument("archive", type=Path)
        if action == "exercise":
            p.add_argument("--cache", type=Path, default=CACHE)
            p.add_argument("--image", required=True)
            p.add_argument("--out", type=Path, required=True)
        if action in ("new", "stage", "decide"):
            p.add_argument("archive", type=Path)
            p.add_argument("--cache", type=Path, default=CACHE)
            p.add_argument(
                "--initial", type=Path, help="Live starting design JSON; omit for a blank extension"
            )
        if action in ("status", "call", "serve", "stage", "decide"):
            p.add_argument("session", type=Path)
            p.add_argument(
                "--head", required=action != "status", help="Last externally retained dialogue head"
            )
        if action == "call":
            p.add_argument("request", type=Path, help="JSON with tool and args")
        if action in ("stage", "decide"):
            p.add_argument("--image", required=True)
        if action == "stage":
            p.add_argument("--ttl", type=int, default=900)
        if action in ("decide", "revert"):
            p.add_argument("review", type=Path)
            p.add_argument("--approval", required=True)
        if action == "decide":
            group_decide = p.add_mutually_exclusive_group(required=True)
            group_decide.add_argument("--accept", action="store_true")
            group_decide.add_argument("--reject", action="store_true")
        if action in ("new", "stage", "decide", "revert"):
            p.add_argument("--out", type=Path, required=True)


def serve(session, head):
    from .mcp import build

    ledger.open_session(session, head)

    def call(tool, args):
        nonlocal head
        head, response = ledger.step(session, head, dict(tool=tool, args=args))
        return dict(response, head=head)

    build(call).run(transport="stdio")


def run(args):
    if args.action == "check":
        from .verification import load

        return load(args.archive)
    if args.action == "exercise":
        from . import rehearsal

        data = rehearsal.run(args.archive, args.cache, args.image, args.out)
        return dict(cases=len(data["cases"]), policy=data["policy"])
    if args.action == "plan":
        return probe.standard()
    if args.action == "new":
        return host.start(args.archive, args.cache, args.initial, args.out)
    if args.action == "revert":
        return host.revert(args.review, args.out, args.approval, (CACHE,))
    if args.action == "status":
        dialog, _, head, events = ledger.open_session(args.session, args.head)
        return dict(
            dialog.status(),
            head=head,
            verified_against_external_head=args.head is not None,
            events=events,
        )
    if args.action == "call":
        action = ledger.request(ledger.load(args.request))
        head, response = ledger.step(args.session, args.head, action)
        return dict(response, head=head)
    if args.action == "serve":
        return serve(args.session, args.head)
    reviewed = host.examine(
        args.archive, args.cache, args.initial, args.session, args.head, args.image
    )
    if args.action == "stage":
        return host.stage(reviewed, args.out, args.ttl)
    return host.decide(reviewed, args.review, args.out, args.approval, args.accept)


def main(args):
    try:
        info = run(args)
    except (
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("invalid_studio_input") from exc
    if info is not None:
        print(json.dumps(info, sort_keys=True, allow_nan=False))
        if info.get("ok") is False or info.get("status") in ("blocked", "expired"):
            return 1
    return 0
