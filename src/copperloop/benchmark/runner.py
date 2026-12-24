"""Run a deterministic baseline or a live agent on a bounded set of bundled cases."""

import json
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from ..agent import replay
from ..models import DEFAULT_MODEL, live_model
from ..trial import kicad_version, run_trial
from .dataset import load, materialize
from .metrics import aggregate, result_row
from .report import render
from .verify import verify


def benchmark(args) -> int:
    data = load()
    cases = data.select(args.cases)
    if args.action == "list":
        print(f"{data.version} · {len(cases)} cases")
        print("ID      Category  Layout     Fill     Plans   Budget")
        for c in cases:
            print(
                f"{c.id}   {c.category:<9} {c.layout:<9} {c.target:5g}%    {len(c.task().plans):2}       {c.attempts}"
            )
        return 0

    version = kicad_version()
    offline = args.action == "run" and args.strategy in ("fixed", "density")
    if offline and (args.model or args.dsh):
        raise ValueError("Choose --strategy single or feedback for a live model")
    args.out.mkdir(parents=True, exist_ok=True)
    root = Path(
        mkdtemp(prefix=datetime.now().strftime("bench-%Y%m%d-%H%M%S-"), dir=args.out)
    ).resolve()
    print(f"Workspace: {root}", flush=True)
    if args.action == "verify":
        return verify(cases, root, data.version, version)

    planner = "scripted" if offline else args.model or DEFAULT_MODEL
    print(f"{args.strategy} · {planner} · {len(cases)} pre-approved fixture cases", flush=True)
    rows = []
    for case in cases:
        folder = root / case.id
        folder.mkdir()
        task = case.task(single=args.strategy == "single")
        model = (
            replay(task, density=args.strategy == "density")
            if offline
            else live_model(planner, dsh=args.dsh)
        )
        print(f"\n{case.id} · {case.layout} · target {case.target:g}%", flush=True)
        try:
            materialize(case.layout, folder / "before.kicad_pcb")
            outcome = run_trial(folder, case.prompt(), task, model, planner, version, confirm=None)
            row = result_row(case, task.max_attempts, outcome)
        except (ValueError, OSError, RuntimeError) as exc:
            # Exclude provider responses, raw exception bodies and filesystem paths.
            row = result_row(case, task.max_attempts, None, error=type(exc).__name__)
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
    return int(bool(metrics["unexpected_passes"]))
