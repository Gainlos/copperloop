"""Replay source commitments or measure a fresh copy in an isolated container."""

import json
from pathlib import Path

from ..blind.workorder import parse
from . import cohort, fetch


def arguments(cmd):
    actions = cmd.add_parser(
        "intake", help="Check the fixed v38 KiCad project cohort"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "sources", "screen", "compare"):
        p = actions.add_parser(name)
        p.add_argument("archive", type=Path)
        if name in {"sources", "screen"}:
            p.add_argument("--cache", type=Path, default=fetch.DEFAULT_CACHE)
        if name == "sources":
            p.add_argument(
                "--fetch",
                action="store_true",
                help="Download missing public files at locked revisions",
            )
        if name == "screen":
            p.add_argument("--image", required=True, help="Local build of Dockerfile.kicad")
            p.add_argument("--out", required=True, type=Path)
        if name == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def main(args):
    a = args.archive
    if args.action == "check":
        result = cohort.verify(a)
    elif args.action == "sources":
        cohort.lock(a)
        files = fetch.fetch_sources(
            a / "sources.json", args.cache, a / "source-lock.json", offline=not args.fetch
        )
        print(
            json.dumps(
                dict(
                    projects=len(files["sources"]),
                    files=sum(len(x["files"]) for x in files["sources"]),
                )
            )
        )
        return 0
    elif args.action == "screen":
        cohort.run(a, args.cache, args.image, args.out)
        return 0
    else:
        paths = [p / "measurements.json" for p in args.runs]
        if paths[0].samefile(paths[1]):
            raise ValueError("provide distinct replay files")
        result = cohort.aggregate(a, *(parse(p.read_bytes()) for p in paths))
    print(
        json.dumps(
            {
                "counts": result["counts"],
                "admitted_tasks": result["admitted_tasks"],
                "projects": [
                    {k: r[k] for k in ("id", "status", "blockers", "repeat")}
                    for r in result["records"]
                ],
            },
            sort_keys=True,
        )
    )
    return 0
