"""Common execution path for individual edits and benchmark fixtures."""

import asyncio
import json
import shutil
from collections.abc import Callable
from pathlib import Path

from .board import Pour, inspect_board, kicad, plot
from .experiment import Task, measure
from .report import render


def kicad_version() -> str:
    version = kicad("version", cwd=Path.cwd())
    if not version.startswith("10."):
        raise RuntimeError(f"Expected KiCad 10.x, found {version}")
    return version


def run_trial(
    run: Path,
    prompt: str,
    task: Task,
    model,
    planner: str,
    version: str,
    *,
    confirm: Callable[[Pour], bool] | None,
) -> dict | None:
    """Run against an isolated before.kicad_pcb. Only built-in fixtures can omit review."""
    from .agent import execute

    before = run / "before.kicad_pcb"
    first = measure(before, before, task.plans[0], task)
    inspect_board(before)
    preapproved = confirm is None
    approve = (lambda _: True) if confirm is None else confirm
    outcome = asyncio.run(execute(run, prompt, task, model, approve))
    if outcome is None:
        return None
    attempts = outcome["attempts"]
    goal = Pour.model_validate(attempts[-1]["plan"])
    last = attempts[-1]["grade"]
    folder = run / "attempts" / f"{len(attempts):02d}"
    for filename in ("after.kicad_pcb", "after.drc.json"):
        shutil.copyfile(folder / filename, run / filename)
    plot(before, attempts[0]["plan"]["layer"])
    plot(run / "after.kicad_pcb", goal.layer)
    for attempt in attempts[:-1]:
        plot(
            run / "attempts" / f"{attempt['attempt']:02d}" / "after.kicad_pcb",
            attempt["plan"]["layer"],
        )
    if planner == "scripted":
        # FunctionModel estimates tokens. Never present them as provider measurements.
        outcome["usage"]["input_tokens"] = outcome["usage"]["output_tokens"] = None
    summary = {
        "kicad": version,
        "planner": planner,
        "approval": "fixture" if preapproved else "manual",
        "task": task.model_dump(),
        "goal": goal.model_dump(),
        "before": first,
        "after": last,
        **outcome,
    }
    (run / "result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    render(run, summary)
    return summary
