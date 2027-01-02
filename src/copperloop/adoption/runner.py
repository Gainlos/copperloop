"""Review and explicitly accept, reject or restore local copies of a probe revision."""

import json
from pathlib import Path

from ..engineering import review
from ..pool.catalog import CACHE
from ..revision import core
from ..transferlab.contract import need
from . import archive, inspection, study, transaction


def arguments(cmd):
    sub = cmd.add_parser(
        "adoption", help="Review a monitor and its probe clock as one revision"
    ).add_subparsers(dest="action", required=True)
    for name in (
        "check",
        "inspect",
        "prepare",
        "stage",
        "decide",
        "restore",
        "exercise",
        "compare",
    ):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name == "check":
            continue
        if name == "inspect":
            p.add_argument("case", choices=sorted(study.CASES))
            continue
        if name == "compare":
            p.add_argument("batches", nargs=2, type=Path)
            continue
        p.add_argument("--cache", type=Path, default=CACHE)
        if name in ("prepare", "stage", "decide"):
            p.add_argument("order")
        if name in ("stage", "decide", "exercise"):
            p.add_argument("--image", required=True)
        if name in ("stage", "decide", "restore"):
            p.add_argument("--session", required=True, type=Path)
        if name in ("stage", "decide"):
            p.add_argument("--pair", required=True, type=Path)
        if name in ("decide", "restore"):
            p.add_argument("--approval", required=True)
        if name == "prepare":
            p.add_argument(
                "--arm", choices=("guarded", "joint", "fixed", "keep"), default="guarded"
            )
        if name == "stage":
            p.add_argument("--ttl", type=int, default=900)
        else:
            p.add_argument("--out", required=True, type=Path)
        if name == "decide":
            p.add_argument("--choice", choices=("approve", "reject"), required=True)


def guarded(root, protected):
    need(".." not in root.parts and not root.is_symlink(), "storage")
    need(all(not root.resolve().is_relative_to(p.resolve()) for p in protected), "protected_path")


def local(args):
    policy = archive.pinned(args.archive)
    paths = (args.archive.parent, args.cache)
    if args.action == "restore":
        guarded(args.session, paths)
        return transaction.revert(args.session, args.out, approval=args.approval, protected=paths)
    if args.action == "exercise":
        data = study.run(args.archive, args.cache, args.image, args.out)
        return dict(cases=len(data["results"]), identity=data["policy"], paired=False)
    catalog = inspection.Catalog.read(args.archive, args.cache, policy)
    ticket = catalog.ticket(args.order)
    if args.action == "prepare":
        return inspection.prepare(ticket, args.out, paths, args.arm)
    pair = args.pair
    guarded(pair, paths)
    paths = (*paths, pair)
    guarded(args.session, paths)
    need(not pair.resolve().is_relative_to(args.session.resolve()), "input_in_session")
    before, after = (review.files(pair / name) for name in ("before", "after"))

    def verify(a, b):
        return ticket.verify(args.image, a, b)

    if args.action == "stage":
        from .card import render

        packet = transaction.stage(
            args.order, before, after, verify, args.session, ttl_seconds=args.ttl, protected=paths
        )
        core._write_record(args.session / "stage.json", packet)
        with (args.session / "review.html").open("x", encoding="utf-8") as stream:
            stream.write(render(packet))
        return packet
    return transaction.decide(
        args.order,
        before,
        after,
        verify,
        args.session,
        args.out,
        action=args.choice,
        approval=args.approval,
        protected=paths,
    )


def run(args):
    if args.action == "compare":
        need(args.batches[0].resolve() != args.batches[1].resolve(), "distinct_batches")
        return archive.compare(
            args.archive, *(core._read_record(p / "measurements.json") for p in args.batches)
        )["totals"]
    if args.action in ("check", "inspect"):
        report = archive.load(args.archive)
        return report["totals"] if args.action == "check" else report["results"][args.case]
    return local(args)


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
