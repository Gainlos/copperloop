"""Offline audit and explicit local, native replay for the four calibration orders."""

import json
from pathlib import Path

from ..engineering import review
from ..pool import catalog
from ..revision import core
from . import (
    archive,
    audit,
    complete,
    exporter,
    isolation,
    originals,
    participant,
    qualification,
    replay,
    validation,
)
from .contract import JOBS, need


def arguments(cmd):
    actions = cmd.add_parser(
        "transfer", help="Check across three admitted KiCad development projects"
    ).add_subparsers(dest="action", required=True)
    for action in (
        "check",
        "report",
        "incident",
        "interim",
        "sources",
        "solve",
        "export",
        "verify",
        "screen",
        "compare",
    ):
        p = actions.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("check", "incident", "interim"):
            continue
        if action == "report":
            p.add_argument("--out", type=Path, required=True)
            continue
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)
            continue
        p.add_argument("--cache", type=Path, default=catalog.CACHE)
        if action == "sources":
            p.add_argument(
                "--download",
                action="store_true",
                help="Allow network access to fetch the three pinned development sources",
            )
            continue
        if action != "screen":
            p.add_argument("job", choices=sorted(JOBS))
        if action == "solve":
            p.add_argument("--pairs", type=int, default=289)
            p.add_argument("--steps", type=int, default=131072)
        if action == "export":
            p.add_argument("design", type=Path)
        if action == "verify":
            p.add_argument("submission", type=Path)
        if action in ("verify", "screen"):
            p.add_argument("--image", required=True)
        p.add_argument("--out", type=Path, required=True)


def run(args):
    folder = args.archive
    if args.action == "incident":
        return audit.load(folder)["totals"]
    if args.action == "interim":
        return validation.load(folder)["totals"]
    protocol = archive.pinned(folder)
    if args.action == "check":
        return archive.load(folder)["totals"]
    if args.action == "report":
        from . import report

        core._fresh(args.out, (folder, catalog.CACHE))
        report.render(folder, args.out)
        return archive.load(folder)["totals"]
    if args.action == "compare":
        return archive.compare(folder, args.runs)
    refs = originals.references(folder.parent)
    if args.action == "sources":
        return {
            key: originals.load(refs, key, args.cache, args.download).source()
            for key in originals.COMMITS
        }
    core._fresh(args.out, (folder, args.cache))
    if args.action == "screen":
        data = replay.run(folder, args.cache, args.image, args.out)
        return dict(attempts=len(data["cases"]), policy=protocol)
    job = args.job
    source = job.split("-")[0]
    base = originals.load(refs, source, args.cache)
    if args.action == "solve":
        need(0 <= args.pairs <= 289 and 0 <= args.steps <= 131072, "budget_range")
        plan = participant.solve(job, base.snapshot[base.paths["pcb"]], args.pairs, args.steps)
        args.out.mkdir(parents=True)
        core._write_record(args.out / "search.json", plan)
        if plan["channels"]:
            core._write_record(args.out / exporter.DESIGN, dict(job=job, channels=plan["channels"]))
        return dict(
            job=job,
            proposed=bool(plan["channels"]),
            selection=plan["selection"],
            placement=plan["placement"],
        )
    if args.action == "export":
        path = args.design
        need(path.is_file() and not path.is_symlink(), "design_file")
        with path.open("rb") as stream:
            cells = exporter.decode(stream.read(16385), job)
        raw = complete.compile_files(base, job, cells)
        receipt = complete.verify(base, job, raw)
        core._write_snapshot(args.out, raw)
        need(review.files(args.out) == raw, "write_drift")
        return receipt
    core._fresh(args.out, (args.submission,))
    raw = review.files(args.submission)
    image = isolation.resolve(args.image)
    grade = qualification.evaluate(base, job, image, raw)
    need(
        review.files(args.submission) == raw
        and protocol == archive.pinned(folder)
        and originals.load(refs, source, args.cache).source() == base.source(),
        "input_drift",
    )
    args.out.mkdir(parents=True)
    core._write_record(args.out / "grade.json", dict(grade, job=job, image=image, policy=protocol))
    return dict(
        status=grade["status"],
        issue=grade.get("issue"),
        failed=grade.get("analysis", {}).get("failed", []),
        physical=grade.get("physical", {}).get("checks", {}),
        production_approved=False,
    )


def main(args):
    try:
        info = run(args)
    except (
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("malformed_transfer_record") from exc
    print(json.dumps(info, sort_keys=True, allow_nan=False))
    if args.action == "verify":
        return {"pass": 0, "unresolved": 2}.get(info["status"], 1)
    if args.action in ("compare", "check") and not info["calibrated"]:
        return 2
    if args.action == "solve" and not info["proposed"]:
        return 1
    return 0
