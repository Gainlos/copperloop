"""Unified operator CLI. Only explicit live execution can reach a provider."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..eco.runner import write
from ..real.sources import read_source
from . import open_map, spatial
from .audit import read_archive, replay, report, require, validate
from .board import Route, evaluate, submit
from .matrix import calibrated, design, execute, install, schedule
from .registry import prepare, registry, source_files


def arguments(cmd):
    actions = cmd.add_parser("eval", help="Real-board reference-plane benchmark").add_subparsers(
        dest="action", required=True
    )
    for name, help_text in (
        ("list", "List historical task splits at first release"),
        ("schema", "Print the stable paired archive JSON Schema"),
        ("overlap", "Check two local screen inventories for shared projects offline"),
        ("networks", "Screen local paired schematics and boards for passive networks"),
        ("screen", "Screen local KiCad source families with native DRC before task selection"),
        ("diagnose", "Trace v1 or ECO ablation results to submissions and feedback offline"),
        ("audit-diff", "Compare labeled grader audits and check gate sensitivity offline"),
        ("check", "Validate a paired archive offline and print JSON coverage"),
        ("fetch", "Download and verify pinned project files"),
        ("audit", "Rebuild the v0.9.3 false-acceptance and false-rejection fixtures in KiCad"),
        ("verify", "Check archived start and witness against KiCad"),
        ("plan", "Write an execution manifest without connecting to a provider"),
        ("preflight", "Run live model calibration preflight before paid evaluation"),
        ("run", "Run deterministic controls, optionally the full paid matrix"),
        ("report", "Validate records offline and render an interactive dashboard"),
        ("replay", "Rebuild every unique submitted route in KiCad"),
        ("export", "Write the public task data"),
        ("grade", "Grade a waypoint JSON or a submitted board against trusted sources"),
        ("harbor", "Export a task with an isolated Harbor verifier"),
    ):
        p = actions.add_parser(name, help=help_text)
        if name == "schema":
            continue
        if name == "overlap":
            p.add_argument("first", type=Path)
            p.add_argument("second", type=Path)
            p.add_argument("--out", type=Path, required=True)
            continue
        if name == "networks":
            p.add_argument("source", type=Path)
            p.add_argument("--inventory", type=Path, required=True)
            p.add_argument(
                "--match-by-pins",
                action="store_true",
                help="Reconcile escaped slashes only when complete terminal sets agree",
            )
            p.add_argument("--out", type=Path, required=True)
            continue
        if name == "screen":
            p.add_argument("source", type=Path)
            p.add_argument("--out", type=Path, required=True)
            continue
        if name in ("diagnose", "audit-diff"):
            p.add_argument(
                "summary", type=Path, metavar="baseline" if name == "audit-diff" else "summary"
            )
            if name == "audit-diff":
                p.add_argument("candidate", type=Path)
            p.add_argument("--out", type=Path, required=True, help="New evidence directory")
            continue
        if name == "check":
            p.add_argument("summary", type=Path)
            continue
        if name not in ("list", "plan", "report"):
            p.add_argument("--cache", type=Path, default=Path("runs/upstream"))
        if name in ("grade", "export", "harbor"):
            p.add_argument("task", choices=registry())
        elif name not in ("report", "replay", "list", "preflight", "audit"):
            p.add_argument("--case", choices=registry(), action="append")
        if name in ("report", "replay"):
            p.add_argument("summary", type=Path)
        if name in ("export", "harbor"):
            p.add_argument(
                "--legacy-map", action="store_true", help="Use pre-v0.9.3 merged obstacles"
            )
        if name == "audit":
            p.add_argument(
                "--check",
                type=Path,
                help="Compare the new results to an existing native audit archive",
            )
        if name == "grade":
            p.add_argument("submission", type=Path)
        if name == "verify":
            p.add_argument("--evidence", type=Path, default=Path("docs/evaluation"))
        if name in ("run", "plan", "preflight"):
            p.add_argument(
                "--profile",
                choices=["20k", "open", "paired", "paired-hybrid"],
                help="paired compares four spatial inputs, paired-hybrid adds a solver-assisted arm, open uses v0.9.3 maps, 20k keeps the v0.9.2 live protocol",
            )
            p.add_argument(
                "--cohort",
                choices=["core4"],
                help="Calibrated study without RedAtlas. Omit for the full five-model study.",
            )
            p.add_argument(
                "--live",
                action="store_true",
                help="Select live models; paid only with preflight or run",
            )
        if name == "plan":
            p.add_argument(
                "--calibrated",
                action="store_true",
                help="Emit calibrated v0.9.1 live plan (requires --live)",
            )
        if name == "run":
            p.add_argument(
                "--preflight",
                type=Path,
                help="Verified preflight directory required for --live runs",
            )
            p.add_argument("--jobs", type=int, default=3)
            p.add_argument(
                "--limit",
                type=int,
                help="Stop at this schedule index, including controls. Resume only after inspecting each transport log.",
            )
            p.add_argument(
                "--resume", action="store_true", help="Reuse completed sessions in this exact plan"
            )
        if name not in ("list", "fetch", "verify"):
            p.add_argument("--out", type=Path, required=name not in ("report", "replay"))


def verify(tasks, cache, folder):
    proof = {
        "E14": json.loads((folder / "e14.json").read_bytes()),
        **json.loads((folder / "holdout.json").read_bytes()),
    }
    with TemporaryDirectory() as tmp:
        for k in tasks:
            dest = Path(tmp) / k
            b = prepare(k, dest, cache)
            entry = proof[k]
            require(b.spec == registry()[k]["spec"], "spec")
            fail = evaluate(b, b.start, dest / "negative")
            ok = submit(b, entry["passing_witness"]["points"][1:-1], dest / "positive")
            require(fail == entry["failed_start"] and fail["outcome"] == "projection", f"{k} start")
            require(ok == entry["passing_witness"] and ok["passed"], f"{k} witness")
            print(
                f"{k} gap (mm) {fail['metrics']['gap_mm']} -> {ok['metrics']['gap_mm']}", flush=True
            )


def grade(task, submission, out, cache):
    out.mkdir(parents=True)
    b = prepare(task, out / "order", cache)
    if submission.suffix == ".kicad_pcb":
        result = evaluate(b, submission, out / "verified")
    else:
        if submission.suffix != ".json" or submission.stat().st_size > 8192:
            raise ValueError("Expected small waypoint JSON or .kicad_pcb")
        route = Route.model_validate_json(submission.read_bytes())
        result = submit(b, route.waypoints, out / "verified")
    write(out / "result.json", result)
    print(result["outcome"])
    return 0 if result["passed"] else 1


def main(args):
    records = registry()
    action = args.action
    if getattr(args, "cohort", None) and not args.live:
        raise ValueError("--cohort requires --live")
    tasks = getattr(args, "case", None) or list(records)
    if action == "overlap":
        from ..corpus import overlap

        return overlap.run(args)
    if action == "networks":
        from ..corpus import networks

        return networks.run(args)
    if action == "screen":
        from ..corpus import screen

        return screen.run(args)
    if action in ("diagnose", "audit-diff"):
        from . import evidence

        return evidence.run(args)
    if action == "schema":
        print(Path(__file__).with_name("paired.schema.json").read_text(encoding="utf-8").strip())
        return 0
    if action == "check":
        from .comparison import PROTOCOL

        data = read_archive(args.summary)
        if data["plan"]["protocol"] != PROTOCOL:
            raise ValueError("Use eval report for legacy studies")
        print(json.dumps(data["coverage"], allow_nan=False))
        return 0
    if action == "audit":
        from .grader_audit import run

        return run(args.out, args.cache, args.check)
    if getattr(args, "profile", None) in ("open", "paired", "paired-hybrid"):
        from . import comparison, open_study

        study = open_study if args.profile == "open" else comparison

        if getattr(args, "calibrated", False):
            raise ValueError("--calibrated and --profile are mutually exclusive")
        if action == "preflight":
            from . import isolated

            return isolated.main(args, tasks)
        options = {"hybrid": True} if args.profile == "paired-hybrid" else {}
        plan = study.design(tasks, args.live, **options)
        if action == "plan":
            install(args.out, plan)
            print(len(list(schedule(plan))), "scheduled sessions")
            return 0
        if args.limit is not None or args.resume or (args.preflight and not args.live):
            raise ValueError(
                "Study requires a fresh directory, no --limit/--resume, and --preflight only for --live"
            )
        data = asyncio.run(study.execute(args.out, args.cache, plan, args.jobs, args.preflight))
        validate(data)
        report(data, args.out / "report.html")
        if args.live:
            counts = data["coverage"]["overview"]
            print(counts["observed"], "observed,", counts["remaining"], "unrun")
            return 0 if counts["complete"] else 1
        return 0
    if getattr(args, "profile", None):
        from . import isolated

        return isolated.main(args, tasks)
    if action == "list":
        for k, rec in records.items():
            print(k, rec["spec"]["split"], rec["source"]["repo"], rec["spec"]["signal"])
    elif action == "fetch":
        for k in tasks:
            rec = records[k]
            project = rec["spec"]["project"]
            if k == "E14":
                read_source(project, args.cache, fetch=True)
            else:
                source_files(project, rec["source"], args.cache, fetch=True)
            print(k, "verified", rec["source"]["commit"])
    elif action == "verify":
        verify(tasks, args.cache, args.evidence)
    elif action in ("report", "replay"):
        data = read_archive(args.summary)
        physical = action == "replay"
        if physical:
            print("Unique routes replayed:", replay(data, args.cache))
        else:
            print("Offline audit only; recorded KiCad results trusted")
        dest = args.out or args.summary.with_suffix(f".{action}.html")
        if dest.resolve() == args.summary.resolve():
            raise ValueError("Refusing to overwrite source summary")
        report(data, dest, physical=physical)
        print(len(data["rows"]), "sessions verified.", dest)
    elif action == "preflight":
        if not args.live:
            raise ValueError("Preflight requires --live")
        from . import calibration

        options = {"cohort": args.cohort} if args.cohort else {}
        return 0 if asyncio.run(calibration.run(args.out, args.cache, **options)) else 1
    elif action in ("run", "plan"):
        if action == "plan":
            if args.calibrated and not args.live:
                raise ValueError("--calibrated requires --live")
            plan = (
                calibrated(tasks, cohort=args.cohort)
                if args.calibrated or args.cohort
                else design(tasks, args.live)
            )
            install(args.out, plan)
            print(len(list(schedule(plan))), "scheduled sessions")
        else:
            if args.live:
                if args.preflight is None:
                    raise ValueError("Live run requires --preflight")
                plan = calibrated(tasks, cohort=args.cohort)
            else:
                plan = design(tasks, False)
            data = asyncio.run(
                execute(
                    args.out,
                    args.cache,
                    plan,
                    args.jobs,
                    resume=args.resume,
                    limit=args.limit,
                    preflight=args.preflight,
                )
            )
            if data is None:
                if (args.out / "breaker.json").exists():
                    tripped = json.loads((args.out / "breaker.json").read_bytes())
                    print(
                        f"Circuit breaker tripped at session {tripped.get('session')}: "
                        f"{tripped.get('reason')}"
                    )
                    return 1
                print("Partial plan saved. Inspect session records before any paid continuation.")
                return 0
            validate(data)
            report(data, args.out / "report.html")
    elif action == "grade":
        return grade(args.task, args.submission, args.out, args.cache)
    elif action == "export":
        with TemporaryDirectory() as tmp:
            geometry = spatial if args.legacy_map else open_map
            view = geometry.public(prepare(args.task, Path(tmp), args.cache))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            write(args.out, view)
    elif action == "harbor":
        from .harbor import bundle

        bundle(args.task, args.out, args.cache, legacy=args.legacy_map)
    return 0
