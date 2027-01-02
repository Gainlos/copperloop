"""Offline development provenance review and participant boundary calibration."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..pool.catalog import CACHE
from ..transferlab.contract import need
from . import archive, boundary, protocol, runtime, verification


def arguments(cmd):
    group = cmd.add_parser(
        "lineage", help="Screen public source relationships and check isolation"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "queue", "screen", "compare", "build", "isolation", "exercise", "pair"):
        p = group.add_parser(name)
        if name != "build":
            p.add_argument("archive", type=Path)
        if name in ("screen", "exercise"):
            p.add_argument("--cache", type=Path, default=CACHE)
            p.add_argument("--out", type=Path, required=True)
        if name in ("screen", "build", "exercise"):
            p.add_argument(
                "--image",
                required=True,
                help="Local native image for screen/build, participant image for exercise",
            )
        if name in ("compare", "pair"):
            p.add_argument("batches", type=Path, nargs=2)


def run(args):
    if args.action == "build":
        return runtime.build(args.image)
    ar = args.archive
    if args.action in ("check", "queue"):
        data = archive.load(ar)
        return data if args.action == "check" else data["review_queue"]
    if args.action == "isolation":
        return verification.load(ar)
    if args.action == "screen":
        need(protocol.lock(ar) == archive.POLICY, "wrong_protocol")
        data = protocol.measure(ar, args.cache, args.image, args.out)
        return dict(pairs=len(data["result"]["cases"]), policy=data["policy"])
    if args.action == "exercise":
        need(boundary.lock(ar) == verification.POLICY, "wrong_protocol")
        data = boundary.run(ar, args.cache, args.image, args.out)
        return boundary.summarize(ar, data)
    check, filename = (
        (archive.check, "measurement.json")
        if args.action == "compare"
        else (verification.check, "measurements.json")
    )
    files = [d / filename for d in args.batches]
    need(not files[0].samefile(files[1]), "distinct_replays")
    return check(ar, *(parse(f.read_bytes()) for f in files))


def main(args):
    try:
        report = run(args)
    except (
        KeyError,
        IndexError,
        TypeError,
        RecursionError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        raise ValueError("malformed_lineage") from exc
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0
