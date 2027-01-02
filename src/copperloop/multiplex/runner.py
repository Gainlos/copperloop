"""Export editable projects from a verified archive, or rerun controlled proposals."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..engineering import review
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import archive, study, validation


def arguments(cmd):
    sub = cmd.add_parser(
        "multiplex", help="Examine two-input monitor circuits, assembly loads and site choices"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "compare", "screen", "atlas", "export", "verify", "report"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "compare":
            p.add_argument("runs", nargs=2, type=Path)
        if action in ("screen", "verify"):
            p.add_argument("--image", required=True)
        if action == "screen":
            p.add_argument("--guest", required=True)
        if action in ("export", "verify"):
            p.add_argument("case", choices=study.roster())
        if action == "verify":
            p.add_argument("folder", type=Path)
        if action in ("export", "screen", "report", "verify"):
            p.add_argument("--out", type=Path, required=True)


def projects(data, key):
    order = key.split("/")[0]
    projects = study.expand(order, data["decisions"][key]["submission"])
    need(projects, "no_delivery")
    for tag, (_, files) in projects.items():
        identity = data["assignments"][key][tag]
        need(review.fingerprint(files) == data["grades"][identity]["submitted"], "file_identity")
    return projects


def bundle(versions):
    return {part + "/" + k: v for part, (_, files) in versions.items() for k, v in files.items()}


def verify(data, key, versions, image, folder, out):
    # Only run pinned, generated example files. Never feed arbitrary edits or
    # unrelated workspaces to the native worker through this archive command.
    need(review.files(folder) == bundle(versions), "unexpected_project")
    image = isolation.resolve(image)
    rows = {}
    for tag, (job, files) in versions.items():
        fresh = study.evaluate(job, files, image)
        identity = data["assignments"][key][tag]
        old = data["grades"][identity]
        validation.inspect_grade(job, files, fresh)
        rows[tag] = dict(status=fresh["status"], unchanged=fresh == old, grade=fresh)
    core._write_record(out, dict(image=image, case=key, rows=rows))
    return dict(
        fresh_native=len(rows),
        unchanged=all(r["unchanged"] for r in rows.values()),
        statuses={k: v["status"] for k, v in rows.items()},
    )


def run(args):
    folder = args.archive
    validation.pinned(folder)
    if args.action == "atlas":
        from . import atlas

        return atlas.report()
    if args.action == "screen":
        data = study.run(folder, args.image, args.guest, args.out)
        return dict(decisions=len(data["decisions"]), native=len(data["grades"]))
    if args.action == "compare":
        paths = [p / "measurements.json" for p in args.runs]
        need(not paths[0].samefile(paths[1]), "distinct_runs")
        return archive.compare(folder, *(parse(p.read_bytes()) for p in paths))["totals"]
    report, data = archive.load(folder, with_data=True)
    if args.action == "check":
        return report["totals"]
    core._fresh(args.out, (folder,))
    need(report["totals"]["calibrated"], "withheld")
    if args.action == "report":
        from . import atlas, dashboard

        page = dashboard.render(report, data, atlas.report())
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(page)
        return report["totals"]
    projects_for_case = projects(data, args.case)
    if args.action == "verify":
        core._fresh(args.out, (args.folder,))
        return verify(data, args.case, projects_for_case, args.image, args.folder, args.out)
    core._write_snapshot(args.out, bundle(projects_for_case))
    return dict(
        case=args.case,
        project_count=len(projects_for_case),
        status=report["rows"][args.case]["status"],
        fresh_native=0,
    )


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
        raise ValueError("unreadable_multiplex_study") from exc
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    if args.action == "verify":
        return 0 if result["unchanged"] else 2
    return 2 if args.action == "compare" and not result["calibrated"] else 0
