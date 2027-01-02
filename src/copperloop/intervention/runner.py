"""Public repair commands and an explicitly separated scripted study."""

import json
from pathlib import Path

from ..repair import repair


def arguments(cmd):
    actions = cmd.add_parser(
        "repair", help="Propose one localized edit to a public P01 or K01 draft"
    ).add_subparsers(dest="action", required=True)
    p = actions.add_parser("propose", help="Make an unapproved proposal in a fresh directory")
    p.add_argument("kit", type=Path)
    p.add_argument("draft", type=Path)
    p.add_argument("--out", required=True, type=Path)
    for action in ("prepare", "exercise", "score", "check", "report"):
        p = actions.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("prepare", "exercise"):
            p.add_argument("kits", type=Path, help="Parent directory of P01 and K01")
        if action == "exercise":
            p.add_argument("starts", type=Path)
        if action == "score":
            p.add_argument("closed", type=Path)
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if action != "check":
            p.add_argument("--out", required=True, type=Path)


def run(args):
    if args.action == "propose":
        info = repair(args.kit, args.draft, args.out)
        return {
            k: info[k]
            for k in ("task", "issues", "method", "status", "reason", "changes", "candidate_sha256")
        }
    from . import session

    if args.action == "prepare":
        session.prepare(args.kits, args.archive.parent / "v37", args.out)
        inputs, key = session.check_inputs(args.archive, args.out)
        return dict(drafts=len(inputs["drafts"]), protocol=key)
    if args.action == "exercise":
        closed = session.close(args.archive, args.kits, args.starts, args.out)
        return dict(drafts=len(closed["trials"]), protocol=closed["protocol"])
    if args.action == "score":
        from .native import run as replay

        measured = replay(args.archive, args.closed, args.out, args.demos)
        return dict(submissions=len(measured["records"]), lock=measured["lock"])
    from . import audit

    data = audit.load(args.archive)
    if args.action == "report":
        from .report import render

        render(data, args.out)
    return dict(submissions=data["unique_submissions"], outcomes=data["total"])


def main(args):
    print(json.dumps(run(args), sort_keys=True))
    return 0
