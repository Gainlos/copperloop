"""Run a bounded, independently graded KiCad experiment."""

import argparse
import shutil
import sys
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import mkdtemp

from pydantic_ai.exceptions import AgentRunError, ModelHTTPError, UsageLimitExceeded

from .board import Pour
from .experiment import Task
from .models import DEFAULT_MODEL, live_model
from .trial import kicad_version, run_trial

SAMPLE = Path(__file__).with_name("bridge.kicad_pcb")


def arguments(argv):
    parser = argparse.ArgumentParser(prog="copperloop", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('copperloop')}")
    cmd = parser.add_subparsers(dest="command", required=True)
    for name in ("demo", "run"):
        item = cmd.add_parser(
            name,
            help="Scripted planner on the fixture"
            if name == "demo"
            else "Live model and manual approval",
        )
        item.add_argument("--out", type=Path, default=Path("runs"))
        item.add_argument(
            "--layer",
            choices=["F.Cu", "B.Cu", "auto"],
            default="F.Cu",
            help="Lock the layer (default F.Cu) or allow either side with auto",
        )
        item.add_argument("--inset", type=float, default=1.0, help="Inset in mm")
        item.add_argument("--clearance", type=float, default=0.3, help="Clearance in mm")
        item.add_argument(
            "--allow-clearance",
            type=float,
            action="append",
            default=[],
            help="Additional permitted clearance in mm (repeatable)",
        )
        item.add_argument("--min-coverage", type=float, default=80, help="Required fill percentage")
        item.add_argument("--max-attempts", type=int, default=3, help="1–4 approved trials")
        if name == "run":
            item.add_argument("--model", default=DEFAULT_MODEL, help=f"Default {DEFAULT_MODEL}")
            item.add_argument(
                "--dsh", action="store_true", help="Use the DeepSeek API key from dsh"
            )
            source = item.add_mutually_exclusive_group()
            source.add_argument("--board", type=Path, default=SAMPLE)
            source.add_argument(
                "--approve-sample",
                action="store_true",
                help="Pre-authorize writes on the bundled test fixture only",
            )
            item.add_argument("--prompt", help="Natural-language task. Must agree with the flags.")
    bench = cmd.add_parser("bench", help="List, verify or evaluate the built-in test suite")
    actions = bench.add_subparsers(dest="action", required=True)
    from .real.sources import DEFAULT_CACHE

    plan = cmd.add_parser("plan", help="Plan a local GND pour near a component on a pinned board")
    plan.set_defaults(action="run", suite="open", cases=[])
    plan.add_argument("--project", choices=["stm32", "caldera"], required=True)
    plan.add_argument("--near", required=True, help="Footprint reference, e.g. C11")
    plan.add_argument(
        "--min-area", type=float, required=True, help="Minimum via-connected fill in mm²"
    )
    plan.add_argument("--max-area", type=float, default=100.0, help="Maximum rectangle area in mm²")
    plan.add_argument("--min-coverage", type=float, default=65.0)
    plan.add_argument(
        "--radius", type=float, default=8.0, help="Maximum distance from via to corners in mm"
    )
    plan.add_argument("--protect-net")
    plan.add_argument("--gap", type=float, help="Minimum gap to protected via rim in mm")
    plan.add_argument("--layer", choices=["F.Cu", "B.Cu", "auto"], default="auto")
    plan.add_argument("--max-attempts", type=int, default=3)
    plan.add_argument("--strategy", choices=["spatial", "single", "feedback"], default="spatial")
    plan.add_argument("--model")
    plan.add_argument("--dsh", action="store_true")
    plan.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    plan.add_argument("--out", type=Path, default=Path("runs"))

    fetch = actions.add_parser("fetch", help="Fetch and verify the pinned GitHub PCBs")
    fetch.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    for action in ("list", "verify", "run"):
        item = actions.add_parser(action)
        item.add_argument("--suite", choices=["synthetic", "real", "open"], default="synthetic")
        item.add_argument(
            "--cache",
            type=Path,
            default=DEFAULT_CACHE,
            help="Pinned inputs for real and open suites",
        )
        item.add_argument(
            "--case", dest="cases", action="append", default=[], help="Case ID (repeatable)"
        )
        if action != "list":
            item.add_argument("--out", type=Path, default=Path("runs"))
        if action == "verify":
            item.add_argument(
                "--replay",
                type=Path,
                help="Rebuild measured edits from an open suite summary without a model",
            )
        if action == "run":
            item.add_argument(
                "--strategy",
                choices=["fixed", "smallest", "density", "spatial", "single", "feedback"],
                help="Offline fixed, smallest, density or spatial. Live single or feedback.",
            )
            item.add_argument("--model", help=f"Live model, defaults to {DEFAULT_MODEL}")
            item.add_argument(
                "--dsh", action="store_true", help="Read the dsh DeepSeek key for live runs"
            )
    from .competition.runner import arguments as competition_arguments
    from .eco.runner import arguments as eco_arguments
    from .evaluation.runner import arguments as eval_arguments
    from .intent.runner import arguments as intent_arguments
    from .placement.runner import arguments as placement_arguments
    from .return_path.runner import arguments as return_arguments
    from .routing.runner import arguments as route_arguments

    eval_arguments(cmd)
    return_arguments(cmd)
    eco_arguments(cmd)
    route_arguments(cmd)
    competition_arguments(cmd)
    intent_arguments(cmd)
    placement_arguments(cmd)
    return parser.parse_args(argv)


def confirm(plan: Pour) -> bool:
    print(
        f"\nReview: {plan.net} on {plan.layer}, inset {plan.inset_mm} mm, "
        f"clearance {plan.clearance_mm} mm."
    )
    try:
        return input("Write a fresh board copy? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def make_task(args) -> Task:
    layers = ("F.Cu", "B.Cu") if args.layer == "auto" else (args.layer,)
    plans = tuple(
        Pour(layer=layer, inset_mm=args.inset, clearance_mm=clearance)
        for clearance in dict.fromkeys([args.clearance, *args.allow_clearance])
        for layer in layers
    )
    return Task(plans=plans, min_coverage=args.min_coverage, max_attempts=args.max_attempts)


def trial(args) -> int:
    from .agent import replay

    task = make_task(args)
    demo = args.command == "demo"
    original = SAMPLE if demo else args.board
    if original.suffix != ".kicad_pcb" or not original.is_file():
        raise ValueError("Expected an existing .kicad_pcb file")
    version = kicad_version()
    model = replay(task) if demo else live_model(args.model, dsh=args.dsh)
    args.out.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=args.out)).resolve()
    print(f"Workspace: {run}", flush=True)
    before = run / "before.kicad_pcb"
    shutil.copyfile(original, before)
    prompt = getattr(args, "prompt", None) or (
        f"Pour GND with at least {task.min_coverage:g}% fill. Prefer {task.plans[0].layer} "
        f"and {args.clearance:g} mm clearance. Keep existing routing. "
        "If needed, reconsider your choice within the allowed parameters."
    )
    preapproved = demo or args.approve_sample
    if demo:
        print("Offline scripted planner · auto-approval restricted to the bundled board")
    elif preapproved:
        print(f"Live model · {args.model} · pre-approved fixture copies only", flush=True)
    else:
        print(f"Live model · {args.model} · approval required for each copy", flush=True)
    summary = run_trial(
        run,
        prompt,
        task,
        model,
        "scripted" if demo else args.model,
        version,
        confirm=None if preapproved else confirm,
    )
    if summary is None:
        print("Declined. No further edits. Any previously approved trials remain in attempts/.")
        return 2
    last = summary["after"]
    print(f"Report: {(run / 'report.html').as_uri()}")
    u = summary["usage"]
    print(
        f"{u['requests']} model turns · {u['tool_calls']} tools · {u['elapsed_seconds']:.2f}s excluding approval"
    )
    if not demo:
        print(f"Tokens: {u['input_tokens']} input · {u['output_tokens']} output")
    print(
        f"{last['errors']} DRC errors · {last['warnings']} warnings · {last['unconnected']} unconnected"
    )
    return 0 if last["passed"] else 1


def main(argv=None) -> int:
    args = arguments(argv)
    try:
        if args.command == "eval":
            from .evaluation.runner import main as evaluate

            return evaluate(args)
        if args.command == "return-path":
            from .return_path.runner import main as return_path

            return return_path(args)
        if args.command == "eco":
            from .eco.runner import main as eco

            return eco(args)
        if args.command == "place":
            from .placement.runner import main as place

            return place(args)
        if args.command == "intent":
            from .intent.runner import main as intent

            return intent(args)
        if args.command == "compete":
            from .competition.runner import main as compete

            return compete(args)
        if args.command == "route":
            from .routing.runner import run

            return run(args)
        if args.command in ("bench", "plan"):
            from .benchmark.runner import benchmark

            return benchmark(args)
        return trial(args)
    except ModelHTTPError as exc:
        print(
            f"Model endpoint returned HTTP {exc.status_code}. Check model and credentials.",
            file=sys.stderr,
        )
    except UsageLimitExceeded:
        print("Planner exceeded the request, tool or token budget.", file=sys.stderr)
    except AgentRunError as exc:
        print(
            f"Agent stopped ({type(exc).__name__}). Check the endpoint and tool trace.",
            file=sys.stderr,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"copperloop: {exc}", file=sys.stderr)
    return 2
