"""A single entry point to the versioned development collection."""

import json
from pathlib import Path

from . import audit, pack, registry


def arguments(cmd):
    group = cmd.add_parser(
        "suite", help="List, build, verify and audit the functional development collection"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("list", "Show qualified tasks, lineage and submission types"),
        ("report", "Validate recorded studies and write an interactive offline review"),
        ("lineage", "Match product outcomes with exact saved-board and CAM identities"),
        ("check-lineage", "Verify the board-level comparison and work-order split audit"),
        ("requirements", "Build the requirement ledger from six archived studies"),
        ("check-requirements", "Recompute all requirement states from archived evidence"),
        ("boundary", "Rebuild and grade the fixed indicator path specimens"),
        ("audit-boundary", "Validate native evidence against original path verdicts"),
        ("check-boundary", "Recheck a recorded indicator boundary study"),
        ("mutations", "Run native geometry grader controls"),
        ("review", "Compare initial and revised native geometry control runs"),
        ("check-review", "Validate a compact paired geometry audit"),
        ("pack", "Build Harbor task packages without private controls by default"),
        ("verify", "Check a package set against trusted file fingerprints"),
        ("audit", "Match a complete pair of Harbor jobs to the native controls"),
        ("policies", "Audit the three public-only receiver policies in separate Harbor jobs"),
        (
            "check-policies",
            "Recompute recorded policy outcomes and current and voltage constraints",
        ),
        ("check", "Recompute the compact transport comparison offline"),
    ):
        p = actions.add_parser(action, help=help_text)
        if action in ("pack", "verify", "list"):
            p.add_argument("--track", choices=sorted(registry.TITLES))
        if action == "list":
            p.add_argument(
                "--json", action="store_true", help="Emit the machine-readable inventory"
            )
        if action in ("requirements", "check-requirements", "report"):
            p.add_argument("root", type=Path, help="Root of the evaluation archives")
            if action in ("requirements", "report"):
                p.add_argument("--out", type=Path, required=True)
            else:
                p.add_argument("archive", type=Path)
        if action in ("lineage", "check-lineage"):
            p.add_argument("root", type=Path)
            if action == "lineage":
                p.add_argument("--out", type=Path, required=True)
        if action == "boundary":
            p.add_argument("initial", type=Path)
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if action in ("audit-boundary", "check-boundary"):
            p.add_argument("archive", type=Path)
        if action in ("boundary", "audit-boundary"):
            p.add_argument("--out", type=Path, required=True)
        if action == "mutations":
            p.add_argument("--workers", type=int, choices=(1, 2), default=1)
        if action == "review":
            p.add_argument("initial", type=Path)
            p.add_argument("revised", type=Path)
        if action == "pack":
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if action in ("pack", "verify"):
            p.add_argument(
                "--with-oracle",
                action="store_true",
                help="Include or expect the private positive control",
            )
        if action in ("verify", "audit", "policies"):
            p.add_argument("bundle", type=Path)
        if action == "policies":
            p.add_argument(
                "--prior",
                type=Path,
                help="An earlier nominal batch, kept outside the primary comparison",
            )
        if action in ("audit", "policies"):
            p.add_argument("jobs", type=Path)
        if action in ("check", "check-policies", "check-review"):
            p.add_argument("archive", type=Path)
        if action in ("pack", "audit", "policies", "mutations", "review"):
            p.add_argument("--out", type=Path, required=True)
        if action in ("pack", "verify", "audit", "policies"):
            p.add_argument("--verifier-image", required=True)


def main(args):
    try:
        return dispatch(args)
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError, UnicodeError) as exc:
        raise ValueError("Malformed suite input") from exc


def dispatch(args):
    if args.action == "list":
        tasks = registry.selected(args.track)
        coverage = registry.coverage(tasks)
        if not args.json:
            for row in tasks.values():
                print(row["name"].ljust(16), row["family"].ljust(30), row["brief"])
            print(
                f"{coverage['variants']} development variants, {coverage['source_projects']} KiCad projects, {coverage['synthetic_brief_families']} synthetic brief families"
            )
            return 0
        result = dict(protocol=registry.PROTOCOL, coverage=coverage, tasks=tasks)
    elif args.action in ("lineage", "check-lineage"):
        from . import lineage

        data = lineage.audit(args.root, out=getattr(args, "out", None))
        result = {k: v for k, v in data.items() if k != "files"}
    elif args.action == "report":
        from .report import render

        result = render(args.root, args.out)
    elif args.action in ("requirements", "check-requirements"):
        from . import ledger

        result = (
            ledger.generate(args.root, args.out)
            if args.action == "requirements"
            else ledger.check(args.root, args.archive)
        )
    elif args.action in ("boundary", "audit-boundary", "check-boundary"):
        from ..indicator import boundary

        if args.action == "boundary":
            boundary.reproduce(args.initial, args.demos, args.out)
            return 0
        result = (
            boundary.review(args.archive, args.out)
            if args.action == "audit-boundary"
            else boundary.check(args.archive)
        )
        print(json.dumps({k: v for k, v in result.items() if k != "trials"}, allow_nan=False))
        return int(not result["accepted"])
    elif args.action == "mutations":
        from .mutations import run

        return run(args.out, args.workers)
    elif args.action in ("review", "check-review"):
        from . import review

        result = (
            review.compare(args.initial, args.revised, args.out)
            if args.action == "review"
            else review.check(args.archive)
        )
        print(json.dumps({k: v for k, v in result.items() if k != "trials"}, allow_nan=False))
        return int(not result["accepted"])
    elif args.action == "pack":
        result = pack.build(
            args.demos, args.out, args.verifier_image, track=args.track, oracle=args.with_oracle
        )
    elif args.action == "verify":
        result = pack.verify(
            args.bundle, args.verifier_image, track=args.track, oracle=args.with_oracle
        )
    elif args.action in ("policies", "check-policies"):
        from . import policies

        if args.action == "policies":
            result = policies.generate(
                args.bundle, args.jobs, args.verifier_image, args.out, args.prior
            )
        else:
            result = policies.check(args.archive)
        print(json.dumps({k: v for k, v in result.items() if k != "trials"}, allow_nan=False))
        return int(not result["complete"])
    elif args.action == "audit":
        result = audit.audit(args.bundle, args.jobs, args.verifier_image, args.out)
    else:
        result = audit.check(args.archive)
    print(json.dumps(result, allow_nan=False))
    return 0
