"""Private scoring and reproducible public review of an issued-product follow-up."""

import argparse
import asyncio
import json
from pathlib import Path

from . import diagnostic, probe, score, study


def arguments(cmd):
    entry = cmd.add_parser("budget", help="Run or verify a three-level output budget experiment")
    commands = entry.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("probe", "Test output limit acceptance on the public T00 fixture"),
        ("freeze", "Commit the schedule and policy after public admission"),
        ("run", "Dispatch fresh quota-controlled sessions on issued kits"),
        ("score", "Grade an already closed private cohort"),
        ("diagnose", "Audit simulator errors on copies of verified decks"),
        ("check", "Reconcile public results without native tools or API access"),
        ("report", "Write a standalone HTML report from a checked archive"),
    ):
        p = commands.add_parser(name, help=help_text)
        if name not in ("probe", "diagnose"):
            p.add_argument("archive", type=Path, help="v35 archive, beside v33 and v34")
            p.add_argument("--lock", type=Path, required=True)
        if name in ("run", "score"):
            p.add_argument("--sessions", type=Path, required=True)
        if name in ("run", "score", "diagnose"):
            p.add_argument("--kits", type=Path, required=True)
        if name == "diagnose":
            p.add_argument("--grades", type=Path, required=True)
            p.add_argument("--summary", type=Path, required=True)
        if name in ("probe", "run"):
            p.add_argument(
                "--live", required=True, action="store_true", help="Opt into live model requests"
            )
        if name in ("probe", "diagnose", "score", "report"):
            p.add_argument("--out", type=Path, required=True)


def main(args: argparse.Namespace):
    from ..blind_study.admission import write

    match args.action:
        case "probe":
            asyncio.run(probe.run(args.out, live=args.live))
        case "freeze":
            write(args.archive / "plan.json", study.contract(args.lock, args.archive))
        case "run":
            study.run(args.sessions, args.kits, args.lock, args.archive, live=args.live)
        case "score":
            data = score.run(args.sessions, args.kits, args.lock, args.archive, args.out)
            print(json.dumps(data["totals"]))
        case "diagnose":
            diagnostic.audit(args.kits, args.grades, args.summary, args.out)
        case _:
            from . import report

            try:
                data = report.load(args.lock, args.archive)
            except (KeyError, IndexError, AttributeError, TypeError) as exc:
                raise ValueError("invalid_budget_archive") from exc
            if args.action == "report":
                report.render(data, args.out)
            print(json.dumps({k: v for k, v in data.items() if k != "trials"}))
    return 0
