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
    from .adjudication.runner import arguments as adjudicate_arguments
    from .adoption.runner import arguments as adoption_arguments
    from .amendments.runner import arguments as amendments_arguments
    from .anchoring.runner import arguments as anchoring_arguments
    from .assembly.runner import arguments as assembly_arguments
    from .bench.runner import arguments as monitor_arguments
    from .biaslab.runner import arguments as biaslab_arguments
    from .blind.runner import arguments as blind_arguments
    from .blind_study.runner import arguments as cohort_arguments
    from .blindprobe.runner import arguments as blindprobe_arguments
    from .budget_study.runner import arguments as budget_arguments
    from .chord.runner import arguments as chord_arguments
    from .comparator.runner import arguments as comparator_arguments
    from .comparison.runner import arguments as experiment_arguments
    from .competition.runner import arguments as competition_arguments
    from .concordance.runner import arguments as concordance_arguments
    from .continuity.runner import arguments as recover_arguments
    from .contrast.runner import arguments as contrast_arguments
    from .coppercost.runner import arguments as coppercost_arguments
    from .crossmeter.runner import arguments as crossmeter_arguments
    from .design.runner import arguments as design_arguments
    from .disclosure.runner import arguments as disclosure_arguments
    from .dispatch.runner import arguments as dispatch_arguments
    from .dockdiag.runner import arguments as dockdiag_arguments
    from .dockeco.runner import arguments as dockeco_arguments
    from .docking.runner import arguments as dock_arguments
    from .eco.runner import arguments as eco_arguments
    from .engineering.runner import arguments as change_arguments
    from .ensemble.runner import arguments as ensemble_arguments
    from .evaluation.runner import arguments as eval_arguments
    from .evidence.runner import arguments as evidence_arguments
    from .expansion.runner import arguments as expansion_arguments
    from .extension.runner import arguments as extend_arguments
    from .fabrication.runner import arguments as fabrication_arguments
    from .fieldrepair.runner import arguments as fieldrepair_arguments
    from .fieldwork.runner import arguments as fieldwork_arguments
    from .filterbench.runner import arguments as filter_arguments
    from .firmware.runner import arguments as firmware_arguments
    from .functional.runner import arguments as circuit_arguments
    from .harbor import arguments as harbor_arguments
    from .holdbench.runner import arguments as holdbench_arguments
    from .hub.runner import arguments as hub_arguments
    from .hubeco.runner import arguments as hubeco_arguments
    from .hubtrial.runner import arguments as hubtrial_arguments
    from .indicator.runner import arguments as indicator_arguments
    from .inspection.runner import arguments as inspection_arguments
    from .intake.runner import arguments as intake_arguments
    from .intent.runner import arguments as intent_arguments
    from .interlock.runner import arguments as interlock_arguments
    from .intervention.runner import arguments as repair_arguments
    from .lampbench.runner import arguments as lampbench_arguments
    from .leverboard.runner import arguments as leverboard_arguments
    from .leverlab.runner import arguments as leverlab_arguments
    from .lightlab.runner import arguments as lightlab_arguments
    from .lineage.runner import arguments as lineage_arguments
    from .marginaudit.runner import arguments as marginaudit_arguments
    from .marginboard.runner import arguments as marginboard_arguments
    from .multiplex.runner import arguments as multiplex_arguments
    from .netboard.runner import arguments as netboard_arguments
    from .netdelivery.runner import arguments as netdelivery_arguments
    from .netsearch.runner import arguments as netsearch_arguments
    from .netwindow.runner import arguments as netwindow_arguments
    from .orderaudit.runner import arguments as orderaudit_arguments
    from .orderlab.runner import arguments as orderlab_arguments
    from .orders.runner import arguments as orders_arguments
    from .panel.runner import arguments as panel_arguments
    from .placement.runner import arguments as placement_arguments
    from .pool.runner import arguments as pool_arguments
    from .portability.runner import arguments as portability_arguments
    from .probework.runner import arguments as probework_arguments
    from .railbench.runner import arguments as railbench_arguments
    from .receivers.runner import arguments as receiver_arguments
    from .replacement.runner import arguments as replacement_arguments
    from .reprobe.runner import arguments as reprobe_arguments
    from .reserveaudit.runner import arguments as reserveaudit_arguments
    from .reserveplan.runner import arguments as reserveplan_arguments
    from .return_path.runner import arguments as return_arguments
    from .revision.runner import arguments as revision_arguments
    from .revisionlab.runner import arguments as revise_arguments
    from .rewire.runner import arguments as rewire_arguments
    from .routeplan.runner import arguments as routeplan_arguments
    from .routing.runner import arguments as route_arguments
    from .sampling.runner import arguments as sampling_arguments
    from .secondread.runner import arguments as secondread_arguments
    from .sense.runner import arguments as sense_arguments
    from .servicebench.runner import arguments as servicebench_arguments
    from .serviceplan.runner import arguments as serviceplan_arguments
    from .sheetdc.runner import arguments as sheetdc_arguments
    from .sheetfem.runner import arguments as sheetfem_arguments
    from .stockaudit.runner import arguments as stockaudit_arguments
    from .stockplan.runner import arguments as stockplan_arguments
    from .stresstest.runner import arguments as stresstest_arguments
    from .studio.runner import arguments as studio_arguments
    from .suite.runner import arguments as suite_arguments
    from .surgelab.runner import arguments as surgelab_arguments
    from .testrepair.runner import arguments as testrepair_arguments
    from .transferlab.runner import arguments as transfer_arguments
    from .veloboard.runner import arguments as veloboard_arguments
    from .velotrial.runner import arguments as velotrial_arguments
    from .wirelab.runner import arguments as wirelab_arguments
    from .workbench.runner import arguments as workbench_arguments

    adjudicate_arguments(cmd)
    workbench_arguments(cmd)
    change_arguments(cmd)
    revision_arguments(cmd)
    repair_arguments(cmd)
    filter_arguments(cmd)
    extend_arguments(cmd)
    studio_arguments(cmd)
    contrast_arguments(cmd)
    transfer_arguments(cmd)
    recover_arguments(cmd)
    lineage_arguments(cmd)
    fieldwork_arguments(cmd)
    revise_arguments(cmd)
    secondread_arguments(cmd)
    concordance_arguments(cmd)
    anchoring_arguments(cmd)
    multiplex_arguments(cmd)
    evidence_arguments(cmd)
    monitor_arguments(cmd)
    sampling_arguments(cmd)
    comparator_arguments(cmd)
    portability_arguments(cmd)
    reprobe_arguments(cmd)
    adoption_arguments(cmd)
    dispatch_arguments(cmd)
    amendments_arguments(cmd)
    orders_arguments(cmd)
    chord_arguments(cmd)
    ensemble_arguments(cmd)
    panel_arguments(cmd)
    dock_arguments(cmd)
    dockdiag_arguments(cmd)
    dockeco_arguments(cmd)
    disclosure_arguments(cmd)
    sheetdc_arguments(cmd)
    sheetfem_arguments(cmd)
    rewire_arguments(cmd)
    wirelab_arguments(cmd)
    hub_arguments(cmd)
    hubeco_arguments(cmd)
    hubtrial_arguments(cmd)
    biaslab_arguments(cmd)
    interlock_arguments(cmd)
    servicebench_arguments(cmd)
    serviceplan_arguments(cmd)
    blindprobe_arguments(cmd)
    leverlab_arguments(cmd)
    leverboard_arguments(cmd)
    crossmeter_arguments(cmd)
    orderlab_arguments(cmd)
    lightlab_arguments(cmd)
    lampbench_arguments(cmd)
    holdbench_arguments(cmd)
    surgelab_arguments(cmd)
    railbench_arguments(cmd)
    veloboard_arguments(cmd)
    velotrial_arguments(cmd)
    stresstest_arguments(cmd)
    probework_arguments(cmd)
    testrepair_arguments(cmd)
    fieldrepair_arguments(cmd)
    orderaudit_arguments(cmd)
    netwindow_arguments(cmd)
    netboard_arguments(cmd)
    netdelivery_arguments(cmd)
    netsearch_arguments(cmd)
    stockplan_arguments(cmd)
    stockaudit_arguments(cmd)
    routeplan_arguments(cmd)
    coppercost_arguments(cmd)
    reserveplan_arguments(cmd)
    reserveaudit_arguments(cmd)
    marginaudit_arguments(cmd)
    marginboard_arguments(cmd)
    intake_arguments(cmd)
    pool_arguments(cmd)
    blind_arguments(cmd)
    cohort_arguments(cmd)
    budget_arguments(cmd)
    replacement_arguments(cmd)
    experiment_arguments(cmd)
    expansion_arguments(cmd)
    suite_arguments(cmd)
    indicator_arguments(cmd)
    fabrication_arguments(cmd)
    firmware_arguments(cmd)
    design_arguments(cmd)
    inspection_arguments(cmd)
    receiver_arguments(cmd)
    harbor_arguments(cmd)
    sense_arguments(cmd)
    assembly_arguments(cmd)
    circuit_arguments(cmd)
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
        if args.command == "replacement":
            from .replacement.runner import main as replacement

            return replacement(args)
        if args.command == "experiment":
            from .comparison.runner import main as experiment

            return experiment(args)
        if args.command == "fabrication":
            from .fabrication.runner import main as fabrication

            return fabrication(args)
        if args.command == "expansion":
            from .expansion.runner import main as expansion

            return expansion(args)
        if args.command == "adjudicate":
            from .adjudication.runner import main as adjudicate

            return adjudicate(args)
        if args.command == "workbench":
            from .workbench.runner import main as workbench

            return workbench(args)
        if args.command == "change":
            from .engineering.runner import main as change

            return change(args)
        if args.command == "revision":
            from .revision.runner import main as revision

            return revision(args)
        if args.command == "pool":
            from .pool.runner import main as pool

            return pool(args)
        if args.command == "repair":
            from .intervention.runner import main as repair

            return repair(args)
        if args.command == "filter":
            from .filterbench.runner import main as filter

            return filter(args)
        if args.command == "extend":
            from .extension.runner import main as extend

            return extend(args)
        if args.command == "studio":
            from .studio.runner import main as studio

            return studio(args)
        if args.command == "contrast":
            from .contrast.runner import main as contrast

            return contrast(args)
        if args.command == "transfer":
            from .transferlab.runner import main as transfer

            return transfer(args)
        if args.command == "recover":
            from .continuity.runner import main as recover

            return recover(args)
        if args.command == "lineage":
            from .lineage.runner import main as lineage

            return lineage(args)
        if args.command == "fieldwork":
            from .fieldwork.runner import main as fieldwork

            return fieldwork(args)
        if args.command == "revise":
            from .revisionlab.runner import main as revise

            return revise(args)
        if args.command == "secondread":
            from .secondread.runner import main as secondread

            return secondread(args)
        if args.command == "concordance":
            from .concordance.runner import main as concordance

            return concordance(args)
        if args.command == "anchoring":
            from .anchoring.runner import main as anchoring

            return anchoring(args)
        if args.command == "multiplex":
            from .multiplex.runner import main as multiplex

            return multiplex(args)
        if args.command == "evidence":
            from .evidence.runner import main as evidence

            return evidence(args)
        if args.command == "monitor":
            from .bench.runner import main as monitor

            return monitor(args)
        if args.command == "sampling":
            from .sampling.runner import main as sampling

            return sampling(args)
        if args.command == "comparator":
            from .comparator.runner import main as comparator

            return comparator(args)
        if args.command == "portability":
            from .portability.runner import main as portability

            return portability(args)
        if args.command == "reprobe":
            from .reprobe.runner import main as reprobe

            return reprobe(args)
        if args.command == "adoption":
            from .adoption.runner import main as adoption

            return adoption(args)
        if args.command == "dispatch":
            from .dispatch.runner import main as dispatch

            return dispatch(args)
        if args.command == "amendments":
            from .amendments.runner import main as amendments

            return amendments(args)
        if args.command == "orders":
            from .orders.runner import main as orders

            return orders(args)
        if args.command == "chord":
            from .chord.runner import main as chord

            return chord(args)
        if args.command == "ensemble":
            from .ensemble.runner import main as ensemble

            return ensemble(args)
        if args.command == "panel":
            from .panel.runner import main as panel

            return panel(args)
        if args.command == "dock":
            from .docking.runner import main as dock

            return dock(args)
        if args.command == "dockdiag":
            from .dockdiag.runner import main as dockdiag

            return dockdiag(args)
        if args.command == "dockeco":
            from .dockeco.runner import main as dockeco

            return dockeco(args)
        if args.command == "disclosure":
            from .disclosure.runner import main as disclosure

            return disclosure(args)
        if args.command == "sheetdc":
            from .sheetdc.runner import main as sheetdc

            return sheetdc(args)
        if args.command == "sheetfem":
            from .sheetfem.runner import main as sheetfem

            return sheetfem(args)
        if args.command == "rewire":
            from .rewire.runner import main as rewire

            return rewire(args)
        if args.command == "wirelab":
            from .wirelab.runner import main as wirelab

            return wirelab(args)
        if args.command == "hub":
            from .hub.runner import main as hub

            return hub(args)
        if args.command == "hubeco":
            from .hubeco.runner import main as hubeco

            return hubeco(args)
        if args.command == "hubtrial":
            from .hubtrial.runner import main as hubtrial

            return hubtrial(args)
        if args.command == "biaslab":
            from .biaslab.runner import main as biaslab

            return biaslab(args)
        if args.command == "interlock":
            from .interlock.runner import main as interlock

            return interlock(args)
        if args.command == "servicebench":
            from .servicebench.runner import main as servicebench

            return servicebench(args)
        if args.command == "serviceplan":
            from .serviceplan.runner import main as serviceplan

            return serviceplan(args)
        if args.command == "blindprobe":
            from .blindprobe.runner import main as blindprobe

            return blindprobe(args)
        if args.command == "leverlab":
            from .leverlab.runner import main as leverlab

            return leverlab(args)
        if args.command == "leverboard":
            from .leverboard.runner import main as leverboard

            return leverboard(args)
        if args.command == "crossmeter":
            from .crossmeter.runner import main as crossmeter

            return crossmeter(args)
        if args.command == "orderlab":
            from .orderlab.runner import main as orderlab

            return orderlab(args)
        if args.command == "lightlab":
            from .lightlab.runner import main as lightlab

            return lightlab(args)
        if args.command == "lampbench":
            from .lampbench.runner import main as lampbench

            return lampbench(args)
        if args.command == "holdbench":
            from .holdbench.runner import main as holdbench

            return holdbench(args)
        if args.command == "surgelab":
            from .surgelab.runner import main as surgelab

            return surgelab(args)
        if args.command == "railbench":
            from .railbench.runner import main as railbench

            return railbench(args)
        if args.command == "veloboard":
            from .veloboard.runner import main as veloboard

            return veloboard(args)
        if args.command == "velotrial":
            from .velotrial.runner import main as velotrial

            return velotrial(args)
        if args.command == "stresstest":
            from .stresstest.runner import main as stresstest

            return stresstest(args)
        if args.command == "probework":
            from .probework.runner import main as probework

            return probework(args)
        if args.command == "testrepair":
            from .testrepair.runner import main as testrepair

            return testrepair(args)
        if args.command == "fieldrepair":
            from .fieldrepair.runner import main as fieldrepair

            return fieldrepair(args)
        if args.command == "orderaudit":
            from .orderaudit.runner import main as orderaudit

            return orderaudit(args)
        if args.command == "netwindow":
            from .netwindow.runner import main as netwindow

            return netwindow(args)
        if args.command == "netboard":
            from .netboard.runner import main as netboard

            return netboard(args)
        if args.command == "netdelivery":
            from .netdelivery.runner import main as netdelivery

            return netdelivery(args)
        if args.command == "netsearch":
            from .netsearch.runner import main as netsearch

            return netsearch(args)
        if args.command == "stockplan":
            from .stockplan.runner import main as stockplan

            return stockplan(args)
        if args.command == "stockaudit":
            from .stockaudit.runner import main as stockaudit

            return stockaudit(args)
        if args.command == "routeplan":
            from .routeplan.runner import main as routeplan

            return routeplan(args)
        if args.command == "coppercost":
            from .coppercost.runner import main as coppercost

            return coppercost(args)
        if args.command == "reserveplan":
            from .reserveplan.runner import main as reserveplan

            return reserveplan(args)
        if args.command == "reserveaudit":
            from .reserveaudit.runner import main as reserveaudit

            return reserveaudit(args)
        if args.command == "marginaudit":
            from .marginaudit.runner import main as marginaudit

            return marginaudit(args)
        if args.command == "marginboard":
            from .marginboard.runner import main as marginboard

            return marginboard(args)
        if args.command == "intake":
            from .intake.runner import main as intake

            return intake(args)
        if args.command == "budget":
            from .budget_study.runner import main as budget

            return budget(args)
        if args.command == "cohort":
            from .blind_study.runner import main as cohort

            return cohort(args)
        if args.command == "blind":
            from .blind.runner import main as blind

            return blind(args)
        if args.command == "suite":
            from .suite.runner import main as suite

            return suite(args)
        if args.command == "indicator":
            from .indicator.runner import main as indicator

            return indicator(args)
        if args.command == "firmware":
            from .firmware.runner import main as firmware

            return firmware(args)
        if args.command == "design":
            from .design.runner import main as design

            return design(args)
        if args.command == "inspect":
            from .inspection.runner import main as inspect

            return inspect(args)
        if args.command == "receivers":
            from .receivers.runner import main as receivers

            return receivers(args)
        if args.command == "harbor":
            from .harbor import main as harbor

            return harbor(args)
        if args.command == "sense":
            from .sense.runner import main as sense

            return sense(args)
        if args.command == "assembly":
            from .assembly.runner import main as assembly

            return assembly(args)
        if args.command == "circuit":
            from .functional.runner import main as circuit

            return circuit(args)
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
