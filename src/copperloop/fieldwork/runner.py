"""Query-only placement with a separate host that verifies editable output."""

import asyncio
import json
from pathlib import Path

from ..blind.workorder import parse
from ..pool.catalog import CACHE
from ..revision import core
from ..transferlab import exporter, originals
from ..transferlab.contract import JOBS, need, validate
from . import archive, study, verification


def arguments(cmd):
    sub = cmd.add_parser(
        "fieldwork", help="Run placement using only MCP contact and spatial queries"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "compare", "solve", "screen", "report"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("screen", "report", "solve"):
            p.add_argument("--out", type=Path, required=True)
        if action in ("screen", "solve"):
            p.add_argument("--guest", required=True, help="Local image ID from lineage build")
            p.add_argument("--cache", type=Path, default=CACHE)
        if action == "solve":
            p.add_argument("job", choices=sorted(JOBS))
            opt = p.add_mutually_exclusive_group()
            opt.add_argument("--masked", action="store_true")
            opt.add_argument("--keepout", type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
        if action == "screen":
            p.add_argument("--image", required=True, help="Local native grading image")
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def plan(args):
    folder, job = args.archive, args.job
    core._fresh(args.out, (folder, args.cache))
    base = originals.load(originals.references(folder.parent), job.split("-")[0], args.cache)
    arm = "masked" if args.masked else ("obstacle" if args.keepout else "full")
    args.out.mkdir(parents=True)
    core._write_record(
        args.out / "attempt.json",
        dict(
            job=job, source=base.source(), arm=arm, keepout=args.keepout, policy=verification.POLICY
        ),
    )
    result = asyncio.run(study.observe(job, base, args.guest, arm, args.keepout, study.bundle()))
    core._write_record(args.out / "observation.json", result)
    if "issue" in result:
        return dict(status="runtime_error", reason=result["issue"], trace=result["trace"])
    stats = verification.conversation(job, arm, result)
    decision = result["submission"]
    if stats["submitted"]:
        size = validate(job, decision["channels"])
        stats.update(lead_mm=size["lead_mm"], vias=size["vias"])
        core._write_record(args.out / exporter.DESIGN, dict(job=job, channels=decision["channels"]))
    return dict(stats, status=decision["status"], graded=False, approved=False)


def run(args):
    folder = args.archive
    verification.pinned(folder)
    if args.action == "check":
        return archive.load(folder)["totals"]
    if args.action == "report":
        from . import report

        core._fresh(args.out, (folder, CACHE))
        report.render(folder, args.out)
        return archive.load(folder)["totals"]
    if args.action == "solve":
        return plan(args)
    if args.action == "screen":
        data = study.run(folder, args.cache, args.image, args.guest, args.out)
        return dict(cases=len(data["grades"]), policy=verification.POLICY)
    files = [p / "measurements.json" for p in args.runs]
    need(not files[0].samefile(files[1]), "distinct_replays")
    return archive.compare(folder, *(parse(f.read_bytes()) for f in files))["totals"]


def main(args):
    try:
        result = run(args)
    except (
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("fieldwork_record") from exc
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    if args.action == "solve":
        return {"proposed": 0, "runtime_error": 2}.get(result["status"], 1)
    return 2 if args.action == "compare" and not result["identical"] else 0
