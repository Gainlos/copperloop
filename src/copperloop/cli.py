"""Run one independent KiCad trial."""

import argparse
import asyncio
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from .board import Pour, grade, inspect_board, kicad, plot, read_board, refill, target_rect
from .report import render

SAMPLE = Path(__file__).with_name("bridge.kicad_pcb")


def arguments(argv):
    parser = argparse.ArgumentParser(prog="copperloop", description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    for name in ("demo", "run"):
        item = cmd.add_parser(
            name,
            help="Scripted planner on the fixture"
            if name == "demo"
            else "Live model and manual approval",
        )
        item.add_argument("--out", type=Path, default=Path("runs"))
        item.add_argument("--layer", choices=["F.Cu", "B.Cu"], default="F.Cu")
        item.add_argument("--inset", type=float, default=1.0, help="Inset in mm")
        item.add_argument("--clearance", type=float, default=0.3, help="Clearance in mm")
        if name == "run":
            item.add_argument("--model", required=True, help="Pydantic AI model identifier")
            item.add_argument("--board", type=Path, default=SAMPLE)
            item.add_argument("--prompt", help="Natural-language task. Must agree with the flags.")
    return parser.parse_args(argv)


def confirm(plan: Pour) -> bool:
    print(
        f"\nReview: {plan.net} on {plan.layer}, inset {plan.inset_mm} mm, "
        f"clearance {plan.clearance_mm} mm."
    )
    try:
        return input("Write a new board copy? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def trial(args) -> int:
    from .agent import execute, replay

    goal = Pour(layer=args.layer, inset_mm=args.inset, clearance_mm=args.clearance)
    demo = args.command == "demo"
    original = SAMPLE if demo else args.board
    if original.suffix != ".kicad_pcb" or not original.is_file():
        raise ValueError("Expected an existing .kicad_pcb file")
    version = kicad("version", cwd=Path.cwd())
    if not version.startswith("10."):
        raise RuntimeError(f"Expected KiCad 10.x, found {version}")
    args.out.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=args.out)).resolve()
    print(f"Workspace: {run}", flush=True)
    before = run / "before.kicad_pcb"
    after = run / "after.kicad_pcb"
    shutil.copyfile(original, before)
    baseline = refill(before)
    inspect_board(before)
    target = target_rect(read_board(before), goal)
    first = grade(before, goal, target, baseline)
    plot(before, goal.layer)
    task = getattr(args, "prompt", None) or (
        f"Pour {goal.net} on {goal.layer} with a {goal.inset_mm} mm board inset "
        f"and {goal.clearance_mm} mm clearance."
    )
    if demo:
        print("Offline scripted planner · auto-approval restricted to the bundled board")
    else:
        print("Live model · manual approval required for the working copy")
    model = replay(goal) if demo else args.model
    applied = asyncio.run(execute(run, task, goal, model, (lambda _: True) if demo else confirm))
    if not applied:
        print("Declined. No candidate was written.")
        return 2
    last = grade(after, goal, target, refill(after))
    plot(after, goal.layer)
    summary = {
        "kicad": version,
        "planner": "scripted" if demo else args.model,
        "goal": goal.model_dump(),
        "before": first,
        "after": last,
    }
    (run / "result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    render(run, summary)
    print(f"Report: {(run / 'report.html').as_uri()}")
    for label, row in [("Before", first), ("After", last)]:
        print(
            f"{label:6s} | {'PASS' if row['passed'] else 'FAIL'} | "
            f"fill {row['coverage_pct']:.2f}% | {row['errors']} errors | "
            f"{row['warnings']} warnings | {row['unconnected']} unconnected"
        )
    return 0 if last["passed"] else 1


def main(argv=None) -> int:
    args = arguments(argv)
    try:
        return trial(args)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"copperloop: {exc}", file=sys.stderr)
        return 2
