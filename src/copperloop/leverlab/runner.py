"""Recompute steady-state evidence without requiring the public product archive."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..blindprobe import audit
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import check, fixture, model

LOCK = "0d55de386d77b6cbef90ef505b2e90687cee68de8c3f3286586f5e082104a834"


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(pin(meta) == LOCK and meta["plan"] == digest((folder / "PLAN.md").read_bytes()), "binding")
    need(
        meta["client"] == audit.CLIENT == pin(audit.protocol(folder.parent / "v87")["client"]),
        "program",
    )
    for k, v in meta["code"].items():
        need(digest(Path(__file__).with_name(k).read_bytes()) == v, "logic")
    payload = folder / "grid.json.gz"
    need(not payload.is_symlink() and payload.stat().st_size <= 500000, "payload")
    buf = payload.read_bytes()
    need(digest(buf) == meta["payload"], "payload")
    data = parse(gzip.decompress(buf))
    need(
        meta["replication"] == [pin(data)] * 2
        and pin(check.simulate(data)) == pin(meta["controls"]),
        "probes",
    )
    return meta


def inspect(design):
    reserves = model.measure(design)
    direct, _ = check.compute(design)
    check.close(reserves, direct)
    return dict(
        design=design,
        parts=[fixture.PARTS[x] for x in fixture.values(design)],
        reserves=dict(zip(fixture.LABELS, reserves, strict=True)),
        failures=model.failed(reserves),
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "leverlab", help="Check public lever detector development assumptions"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "controls", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "inspect":
            for name, values in zip(("feed", "lower", "upper"), fixture.DOMAINS, strict=True):
                p.add_argument(name, type=int, choices=values)
        if action == "compare":
            p.add_argument("capture", type=Path)


def main(args):
    meta = load(args.archive)
    if args.action == "inspect":
        value = inspect((args.feed, args.lower, args.upper))
    elif args.action == "controls":
        value = meta["controls"]
    elif args.action == "compare":
        need(not args.capture.is_symlink() and args.capture.stat().st_size < 500000, "capture")
        with gzip.open(args.capture, "rb") as stream:
            raw = stream.read(5_000_000)
        need(digest(raw) == meta["replication"][0], "reproduction")
        value = dict(same=True)
    else:
        value = check.sweep()
        need(pin(value) == pin(meta["grid"]), "grid")
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
