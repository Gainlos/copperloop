"""Review a local copy after one repair or audit paired public observations."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..pool.catalog import CACHE
from ..transferlab.contract import JOBS, need
from . import archive, host, study, verification


def arguments(cmd):
    sub = cmd.add_parser(
        "revise", help="Check one PCB draft, propose one change and review copies"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "compare", "screen", "propose", "stage", "decide", "revert"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)
        if action in ("check", "compare"):
            continue
        if action not in ("screen", "revert"):
            p.add_argument("job", choices=sorted(JOBS))
            p.add_argument("draft", type=Path)
        if action in ("stage", "decide"):
            p.add_argument("candidate", type=Path)
        if action in ("decide", "revert"):
            p.add_argument("run", type=Path)
            opt = p.add_mutually_exclusive_group(required=True)
            opt.add_argument("--approval", help="Fingerprint retained separately by the reviewer")
            if action == "decide":
                opt.add_argument("--reject", action="store_true")
        if action == "propose":
            p.add_argument("--mode", choices=study.ARMS, default="revise")
        if action in ("screen", "propose"):
            p.add_argument("--guest", required=True)
        if action != "revert":
            p.add_argument("--image", required=True)
        p.add_argument("--cache", type=Path, default=CACHE)
        p.add_argument("--out", type=Path, required=True)


def run(args):
    folder = args.archive
    verification.pinned(folder)
    if args.action == "check":
        return archive.load(folder)["totals"]
    if args.action == "compare":
        files = [p / "measurements.json" for p in args.runs]
        need(not files[0].samefile(files[1]), "distinct_replays")
        return archive.compare(folder, *(parse(p.read_bytes()) for p in files))["totals"]
    if args.action == "screen":
        record = study.run(folder, args.cache, args.image, args.guest, args.out)
        return dict(attempts=len(record["decisions"]), unique=len(record["grades"]))
    if args.action == "propose":
        return host.propose(args)
    return host.review_copy(args)


def main(args):
    try:
        result = run(args)
    except (
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("invalid_review") from exc
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    if args.action == "compare" and (
        not result["equivalent"] or result["rejected_controls"] != result["protocol_controls"]
    ):
        return 2
    return {"blocked": 1, "expired": 1, "declined": 1, "runtime_error": 2}.get(
        result.get("status"), 0
    )
