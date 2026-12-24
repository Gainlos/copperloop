"""Run a deterministic baseline or a live agent on a bounded set of bundled cases."""

import json
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from ..agent import replay
from ..models import DEFAULT_MODEL, live_model
from ..planning.dataset import OpenCase, load_open
from ..planning.objective import OpenTask
from ..planning.policy import spatial_policy
from ..real.dataset import load_real, materialize_real, prepare_clean
from ..real.sources import download, read_source
from ..real.verify import verify_real
from ..trial import kicad_version, run_trial
from .dataset import load, materialize
from .metrics import aggregate, result_row
from .report import render
from .verify import verify


def workspace(out):
    out.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix=datetime.now().strftime("bench-%Y%m%d-%H%M%S-"), dir=out)).resolve()
    print(f"Workspace: {root}", flush=True)
    return root


def benchmark(args) -> int:
    if args.action == "fetch":
        return download(args.cache)
    spatial = args.suite == "open"
    real = args.suite == "real"
    data = load_open() if spatial else load_real() if real else load()
    if args.command == "plan":
        task = OpenTask(
            reference=args.near,
            min_area_mm2=args.min_area,
            max_area_mm2=args.max_area,
            radius_mm=args.radius,
            min_coverage=args.min_coverage,
            protect_net=args.protect_net,
            gap_mm=args.gap,
            max_attempts=args.max_attempts,
            layer=args.layer,
        )
        cases = [OpenCase(id="op-custom", layout=args.project, objective=task)]
    else:
        cases = data.select(args.cases)
    if args.action == "list":
        print(f"{data.version} · {len(cases)} cases")
        if spatial:
            for c in cases:
                print(f"{c.id} · {c.layout} · {c.objective.max_attempts} attempts · {c.prompt()}")
            return 0
        print("ID      Category  Layout   Target     Plans   Budget")
        for c in cases:
            print(
                f"{c.id}   {c.category:<9} {c.layout:<9} {c.target:5g}%    {len(c.task().plans):2}       {c.attempts}"
            )
        return 0

    version = kicad_version()
    if args.action == "verify" and args.replay:
        if not spatial:
            raise ValueError("--replay requires --suite open")
        from ..planning.verify import replay_evidence

        return replay_evidence(
            args.replay, data, args.cases, workspace(args.out), args.cache, version
        )
    if args.action == "run":
        args.strategy = args.strategy or ("spatial" if spatial else "fixed")
        if args.strategy not in ("single", "feedback") and spatial != (args.strategy == "spatial"):
            raise ValueError(
                "Use spatial for offline open planning, fixed/smallest/density for finite cases"
            )
    elif spatial:
        args.strategy = "spatial"
        args.model = None
        args.dsh = False
    if real or spatial:
        if args.action == "run" and args.strategy == "density":
            raise ValueError(
                "The track-density strategy requires a layer choice in the synthetic suite"
            )
        for layout in sorted({c.layout for c in cases}):
            read_source(layout, args.cache)
    offline = (spatial or args.action == "run") and args.strategy in (
        "fixed",
        "density",
        "smallest",
        "spatial",
    )
    if offline and (args.model or args.dsh):
        raise ValueError("Choose --strategy single or feedback for a live model")
    root = workspace(args.out)
    if args.action == "verify" and not spatial:
        if real:
            return verify_real(cases, root, data.version, version, args.cache)
        return verify(cases, root, data.version, version)

    planner = "scripted" if offline else args.model or DEFAULT_MODEL
    print(f"{args.strategy} · {planner} · {len(cases)} pre-approved fixture cases", flush=True)
    rows = []
    for case in cases:
        folder = root / case.id
        folder.mkdir()
        task = case.task(single=args.strategy == "single")
        if args.strategy == "spatial":
            model = spatial_policy()
        elif offline:
            model = replay(
                task, density=args.strategy == "density", smallest=args.strategy == "smallest"
            )
        else:
            model = live_model(planner, dsh=args.dsh)
        print(f"\n{case.id} · {case.layout} · target {case.target:g}%", flush=True)
        try:
            if spatial:
                prepare_clean(case.layout, folder, args.cache)
            elif real:
                materialize_real(case, folder, args.cache)
            else:
                materialize(case.layout, folder / "before.kicad_pcb")
            outcome = run_trial(folder, case.prompt(), task, model, planner, version, confirm=None)
            if spatial and (outcome["before"]["passed"] or outcome["before"]["score"]):
                raise ValueError("Unmodified input earned credit")
            row = result_row(case, task.max_attempts, outcome)
        except (ValueError, OSError, RuntimeError) as exc:
            # Exclude provider responses, raw exception bodies and filesystem paths.
            partial = folder / "partial.json"
            failed = json.loads(partial.read_bytes()) if spatial and partial.is_file() else None
            if failed and offline:
                failed["usage"]["input_tokens"] = failed["usage"]["output_tokens"] = None
            row = result_row(case, task.max_attempts, failed, error=type(exc).__name__)
            print(f"{case.id}: execution error ({row['error']})", flush=True)
        rows.append(row)
        summary = {
            "dataset": data.version,
            "kicad": version,
            "strategy": args.strategy,
            "planner": planner,
            "selected": len(cases),
            "metrics": aggregate(rows),
            "cases": rows,
        }
        (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    render(root, summary)
    metrics = summary["metrics"]
    print(
        f"\nSolved {metrics['passed']}/{metrics['tasks']} · "
        f"recovered {metrics['recovered']}/{metrics['recovery_opportunities']} · "
        f"exhausted controls {metrics['exhausted']}/{metrics['controls']} · "
        f"errors {metrics['errors']}"
    )
    print(f"Report: {(root / 'index.html').as_uri()}")
    if metrics["errors"]:
        return 2
    if args.action == "verify" or args.command == "plan":
        return int(metrics["passed"] != metrics["tasks"])
    return int(bool(metrics["unexpected_passes"]))
