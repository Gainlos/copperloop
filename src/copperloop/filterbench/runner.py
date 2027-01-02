"""Inspect, propose, export and independently verify an SNS07 development change."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..engineering import review
from ..pool import catalog, study
from ..pool import runner as pool_runner
from ..revision import core
from ..suite.pack import require
from . import audit, catalogue, electrical, experiment, participant, project, worker


def arguments(cmd):
    group = cmd.add_parser(
        "filter", help="Verify the SNS07 passive control branch on a real KiCad project"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "sources", "select", "export", "verify", "screen", "compare"):
        p = group.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("sources", "export", "verify", "screen"):
            p.add_argument("--cache", type=Path, default=catalog.CACHE)
        if action == "sources":
            p.add_argument(
                "--fetch", action="store_true", help="Download only the pinned SNS07 files"
            )
        if action == "export":
            p.add_argument("--mpn", help="Exact catalogue item. Default is the public selector.")
        if action in ("verify", "screen"):
            p.add_argument("--image", required=True, help="Local offline KiCad and ngspice image")
        if action == "verify":
            p.add_argument("submission", type=Path)
        if action in ("export", "verify", "screen"):
            p.add_argument("--out", type=Path, required=True)
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def strategies(parts, summary):
    selected = participant.select(parts)["selected"]
    smallest = min(parts, key=lambda k: (parts[k]["uf"], k))
    return {
        name: dict(item=key, status=summary["cases"][key]["status"] if key else "manual")
        for name, key in (
            ("unchanged", experiment.UPSTREAM),
            ("smallest", smallest),
            ("analytical", selected),
        )
    }


def check_one(design, parts, raw, image):
    try:
        receipt = project.inspect(design, raw, parts)
    except ValueError as exc:
        return dict(
            status="invalid_delivery",
            passed=False,
            reason=str(exc),
            submitted=review.fingerprint(raw),
        )
    value = receipt["value"]
    base = experiment.cad(image, design, design.snapshot, project.BASE)
    current = experiment.cad(image, design, raw, value)
    record = dict(image=image, receipt=receipt, base=base, cad=current, production_approved=False)
    if not experiment.same_circuit(current, base, design.recorded, value):
        return dict(**record, status="unresolved", passed=None, reason="unconfirmed_readback")
    simulation = experiment.spice(image, float(current["value"][:-1]))
    if "issue" in simulation:
        return dict(**record, status="unresolved", passed=None, reason=simulation["issue"])
    result = electrical.audit_spice(float(current["value"][:-1]), simulation)
    return dict(**record, status=result["status"], passed=result["passed"], simulation=simulation)


def run(args):
    folder = args.archive
    protocol = experiment.lock(folder)
    if args.action == "sources":
        root = folder.parent / "v39"
        pool_runner.pinned(root)
        row, entry = next(pair for pair in study.roster(root) if pair[0]["id"] == project.ID)
        require(row["split"] == "dev" and row["repo"] == project.UPSTREAM, "unknown_source")
        catalog.verify_cache(row, entry, args.cache, online=args.fetch)
        return dict(project=project.ID, commit=row["commit"], files=len(entry["files"]))
    parts = catalogue.items(folder)
    if args.action == "select":
        return participant.select(parts)
    if args.action == "screen":
        data = experiment.run(folder, args.cache, args.image, args.out)
        return dict(cases=len(data["runs"]), values=len(data["simulation"]), policy=data["policy"])
    if args.action == "compare":
        files = [f / "measurements.json" for f in args.runs]
        require(not files[0].samefile(files[1]), "distinct_replays")
        return audit.compare(folder, *(parse(f.read_bytes()) for f in files))
    if args.action == "check":
        summary = audit.load(folder)
        return dict(
            summary["totals"], controls=summary["negative"], baselines=strategies(parts, summary)
        )
    design, parts = experiment.record(folder, args.cache)
    if args.action == "export":
        key = args.mpn if args.mpn is not None else participant.select(parts)["selected"]
        require(key in parts, "unknown_mpn")
        core._fresh(args.out, (args.cache, folder))
        result = project.export(design, parts[key], args.out)
        return dict(result, item=key, production_approved=False)
    core._fresh(args.out, (args.cache, args.submission, folder))
    raw = review.files(args.submission)
    result = check_one(design, parts, raw, worker.resolve(args.image))
    require(
        review.files(args.submission) == raw and protocol == experiment.lock(folder), "input_drift"
    )
    args.out.mkdir(parents=True)
    core._write_record(args.out / "grade.json", dict(policy=protocol, **result))
    return {k: result[k] for k in ("status", "passed")}


def main(args):
    info = run(args)
    print(json.dumps(info, sort_keys=True, allow_nan=False))
    if args.action == "verify":
        return 0 if info["passed"] else 1 if info["passed"] is False else 2
    return 0
