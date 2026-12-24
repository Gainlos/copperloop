"""Common execution path for individual edits and benchmark fixtures."""

import asyncio
import json
import shutil
from collections.abc import Callable
from pathlib import Path

from .board import Pour, inspect_board, kicad, plot
from .experiment import Task, measure
from .planning.objective import OpenTask
from .real.dataset import EditTask
from .real.edit import Edit
from .real.grading import grade_edit
from .real.sources import copy_rules
from .report import render


def kicad_version() -> str:
    version = kicad("version", cwd=Path.cwd())
    if not version.startswith("10."):
        raise RuntimeError(f"Expected KiCad 10.x, found {version}")
    return version


def plot_trials(run, attempts):
    first = attempts[0]["plan"]
    region = bool(first.get("region"))

    def draw(board, plan, grade):
        plot(board, plan["layer"], full_page=region)
        for layer in grade.get("per_layer_pct", {}):
            if layer != plan["layer"]:
                plot(board, layer, full_page=region, suffix=f".{layer}.svg")

    draw(run / "before.kicad_pcb", first, attempts[0]["grade"])
    for i, attempt in enumerate(attempts, 1):
        folder = run if i == len(attempts) else run / "attempts" / f"{i:02d}"
        draw(folder / "after.kicad_pcb", attempt["plan"], attempt["grade"])


def run_trial(
    run: Path,
    prompt: str,
    task: Task | OpenTask,
    model,
    planner: str,
    version: str,
    *,
    confirm: Callable[[Pour | Edit], bool] | None,
) -> dict | None:
    """Run against an isolated before.kicad_pcb. Only built-in fixtures can omit review."""
    from .agent import execute

    before = run / "before.kicad_pcb"
    if isinstance(task, OpenTask):
        first = None
    elif isinstance(task, EditTask):
        drc = json.loads(before.with_suffix(".drc.json").read_bytes())
        first = grade_edit(before, before, task.plans[0], task, drc)
    else:
        first = measure(before, before, task.plans[0], task)
        inspect_board(before)
    preapproved = confirm is None
    approve = (lambda _: True) if confirm is None else confirm
    outcome = asyncio.run(execute(run, prompt, task, model, approve))
    if outcome is None:
        return None
    attempts = outcome["attempts"]
    if isinstance(task, OpenTask):
        drc = json.loads(before.with_suffix(".drc.json").read_bytes())
        first = grade_edit(before, before, Edit.model_validate(attempts[0]["plan"]), task, drc)
    last = attempts[-1]["grade"]
    folder = run / "attempts" / f"{len(attempts):02d}"
    for filename in ("after.kicad_pcb", "after.drc.json"):
        shutil.copyfile(folder / filename, run / filename)
    copy_rules(before, run / "after.kicad_pcb")
    plot_trials(run, attempts)
    if planner == "scripted":
        # FunctionModel estimates tokens. Never present them as provider measurements.
        outcome["usage"]["input_tokens"] = outcome["usage"]["output_tokens"] = None
    summary = {
        "kicad": version,
        "planner": planner,
        "approval": "fixture" if preapproved else "manual",
        "task": task.model_dump(),
        "goal": attempts[-1]["plan"],
        "before": first,
        "after": last,
        **outcome,
    }
    (run / "result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    render(run, summary)
    return summary
