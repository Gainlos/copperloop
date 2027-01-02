"""Public replication pool checks. The archive stays read-only."""

import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..suite.pack import require
from . import catalog, study

PROTOCOL = "bd95fb9d9a3c88cb09bf895ba00520257a92e68cc98f1a1bbdc39f68d0621ab7"


RESULTS = "c32821c87e75caf46b9e5988ff317d6c2a008a03b2cf5d695a2fc16edd871f14"


def arguments(cmd):
    actions = cmd.add_parser(
        "pool", help="Reproduce the independent v39 KiCad screening cohort"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "sources", "screen", "compare"):
        p = actions.add_parser(name)
        p.add_argument("archive", type=Path)
        if name in {"sources", "screen"}:
            p.add_argument("--cache", type=Path, default=catalog.CACHE)
        if name == "sources":
            p.add_argument(
                "--fetch",
                action="store_true",
                help="Download missing files at fixed revisions",
            )
        if name == "screen":
            p.add_argument("--image", required=True, help="Local build of Dockerfile.kicad")
            p.add_argument("--out", required=True, type=Path)
        if name == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def pinned(folder):
    require(study.lock(folder) == PROTOCOL, "unexpected_pool")


def main(args):
    a = args.archive
    pinned(a)
    if args.action == "sources":
        sources = study.roster(a)
        for row, entry in sources:
            catalog.verify_cache(row, entry, args.cache, online=args.fetch)
        print(
            json.dumps(
                dict(
                    projects=len(sources),
                    files=sum(len(e.get("files", [])) for _, e in sources),
                    unavailable=[row["id"] for row, e in sources if "issue" in e],
                )
            )
        )
        return 0
    if args.action == "screen":
        study.run(a, args.cache, args.image, args.out)
        return 0
    if args.action == "check":
        require(digest((a / "results.lock").read_bytes()) == RESULTS, "unexpected_results")
        result = study.verify(a)
    else:
        paths = [p / "measurements.json" for p in args.runs]
        require(not paths[0].samefile(paths[1]), "provide distinct replay files")
        result = study.aggregate(a, *(parse(p.read_bytes()) for p in paths))
    print(json.dumps(result, sort_keys=True))
    return 0
