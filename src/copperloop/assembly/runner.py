"""Cross-artifact delivery exercises on the same four public circuit tasks."""

import json
from pathlib import Path

from ..functional.analysis import enumerate_options, margins
from ..functional.controls import propose
from ..functional.grade import engines, write_json
from ..functional.spec import TASKS
from .catalogue import bom_bytes, purchase, requirements
from .schematic import linked_board, schematic, write_project
from .verify import BOM, PCB, PROTOCOL, SCH, verify

ARMS = ("unchanged", "minimal", "electrical_first", "joint", "alternate")


def design(task, arm):
    if arm in ("unchanged", "minimal", "electrical_first"):
        choice = propose(task, "robust" if arm == "electrical_first" else arm)
        return choice, purchase(task, choice, constrained=False)
    if arm not in ("joint", "alternate"):
        raise ValueError("Unknown delivery control")
    options = enumerate_options(task)
    _, worst = margins(task, options)
    skip = int(arm == "alternate")
    for index in sorted(range(len(options)), key=lambda i: (-worst[i], i)):
        if worst[index] < 0:
            break
        choice = options[index]
        if order := purchase(task, choice):
            if skip == 0:
                return choice, order
            skip -= 1
    raise RuntimeError("No witness in the public catalogue")


def submit(task, out, choices, order):
    out.mkdir(parents=True, exist_ok=False)
    (out / PCB).write_bytes(linked_board(task, choices))
    (out / SCH).write_bytes(schematic(task, choices))
    (out / BOM).write_bytes(bom_bytes(order))


def export(task, out):
    submit(task, out, *design(task, "unchanged"))
    write_project(task, out)
    write_json(
        out / "requirements.json",
        dict(circuit=task.public(), purchase=requirements(task), protocol=PROTOCOL),
    )
    (out / "instruction.md").write_text(
        f"# Deliver {task.key}\n\n{task.brief}\n\n"
        "Meet every circuit window and the lot procurement rules in requirements.json. "
        "For each adjustable reference edit the quoted Value token in both "
        "submission.kicad_sch and submission.kicad_pcb using its exact catalogue label. "
        "Keep every other byte unchanged, including symbol definitions and LF endings. "
        "Use text editing. GUI re-saving changes the templates.\n\n"
        "Update bom.csv with header reference,sku and exactly one catalogue code per "
        "reference including J1 and J2. Each occurrence consumes one item per board. "
        "Respect footprint, value, minimum voltage, available stock for the whole lot "
        "and cost per unit. Only the PCB, schematic and BOM are collected. "
        "The grader reconstructs the read-only project libraries independently. "
        "Submit once.\n",
        encoding="utf8",
    )


def controls(out):
    versions = engines()
    out.mkdir(parents=True, exist_ok=False)
    trials = []
    for task in TASKS.values():
        for arm in ARMS:
            path = out / task.key / arm
            choices, order = design(task, arm)
            submit(task, path / "submission", choices, order)
            report = verify(task, path / "submission", path / "evidence", versions=versions)
            row = dict(
                task=task.key,
                arm=arm,
                choices=choices,
                order=order,
                submitted_sha256=report.get("submitted_sha256"),
                status=report["status"],
                gates=report.get("gates"),
                purchase=report.get("purchase"),
                worst_margin=report.get("electrical", {}).get("worst_margin"),
            )
            trials.append(row)
            print(task.key, arm, report["status"], flush=True)
    accepted = all(
        t["status"]
        in {
            "unchanged": {"delivery_failure"},
            "minimal": {"delivery_failure", "pass"},
            "electrical_first": {"delivery_failure", "pass"},
            "joint": {"pass"},
            "alternate": {"pass"},
        }[t["arm"]]
        for t in trials
    )
    write_json(
        out / "controls.json",
        dict(
            protocol=PROTOCOL,
            engines=versions,
            trials=trials,
            submissions_per_trial=1,
            agent="not_run",
            accepted=accepted,
        ),
    )
    return 2 if any(t["status"] == "runtime_error" for t in trials) else int(not accepted)


def arguments(cmd):
    group = cmd.add_parser(
        "assembly", help="Verify linked schematic, PCB, BOM and passive circuit behavior"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("export", "Export a project with local component libraries and public work order"),
        ("grade", "Require ERC, DRC, netlist parity, valid sourcing and circuit behavior"),
        ("controls", "Compare electrical-first with joint selection under a single delivery"),
    ):
        parser = actions.add_parser(action, help=help_text)
        if action != "controls":
            parser.add_argument("task", choices=TASKS)
        if action == "grade":
            parser.add_argument("submission", type=Path)
        parser.add_argument("--out", type=Path, required=True)


def main(args):
    if args.action == "controls":
        return controls(args.out)
    task = TASKS[args.task]
    if args.action == "export":
        export(task, args.out)
        return 0
    report = verify(task, args.submission, args.out)
    print(json.dumps({k: report.get(k) for k in ("task", "status", "reason", "gates", "purchase")}))
    return {"pass": 0, "runtime_error": 2}.get(report["status"], 1)
