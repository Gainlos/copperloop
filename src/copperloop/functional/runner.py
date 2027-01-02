"""Portable work orders, independent grading and transparent calibration."""

import json
from pathlib import Path

from .fixture import render
from .grade import grade, write_json
from .spec import TASKS


def arguments(cmd):
    group = cmd.add_parser(
        "circuit", help="Evaluate sampled passive-circuit behavior from KiCad submissions"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action, description in (
        ("list", "List the public development coupons"),
        ("export", "Export only the instructions, requirements and starting PCB"),
        ("grade", "Grade one submitted board in a clean independent directory"),
        ("controls", "Run single-submission controls and passing witnesses"),
        ("census", "Run every catalogue substitution with KiCad and ngspice"),
        ("audit", "Recompute a native census from recorded DRC and simulator logs offline"),
        ("check", "Validate compact measurements against the analytical model offline"),
    ):
        parser = actions.add_parser(action, help=description)
        if action in ("export", "grade"):
            parser.add_argument("task", choices=TASKS)
        if action == "grade":
            parser.add_argument("submission", type=Path)
        if action in ("audit", "check"):
            parser.add_argument("archive", type=Path)
        if action == "census":
            parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=1)
        if action not in ("list", "check"):
            parser.add_argument("--out", type=Path, required=True)


def export(task, out):
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "requirements.json", task.public())
    (out / "submission.kicad_pcb").write_bytes(render(task))
    (out / "instruction.md").write_text(
        f"# {task.key}\n\n{task.brief}\n\n"
        "Use requirements.json for the pin connections, unit conventions, allowed component "
        "labels and test conditions. Every measured limit must hold.\n\n"
        "Edit submission.kicad_pcb as UTF-8 text. Replace only the quoted Value label of each "
        "adjustable part with a label from that part's stock list. Keep the remainder of the "
        "file byte-identical, including whitespace and LF endings. A GUI re-save changes the "
        "template. J1 pin 1 supplies VIN, J2 pin 1 is OUT and both pin 2s are GND. "
        "Submit the PCB once. Explanations and other files carry no credit.\n",
        encoding="utf8",
    )


def main(args):
    action = args.action
    if action == "list":
        for task in TASKS.values():
            print(task.key, task.brief)
        return 0
    if action == "export":
        export(TASKS[args.task], args.out)
        return 0
    if action == "grade":
        result = grade(TASKS[args.task], args.submission, args.out)
        print(json.dumps({k: result.get(k) for k in ("task", "status", "reason", "worst_margin")}))
        return {"pass": 0, "runtime_error": 2}.get(result["status"], 1)
    if action == "controls":
        from .controls import run

        report = run(args.out)
        for row in report["trials"]:
            print(row["task"], row["arm"], row["status"])
        if any(t["status"] == "runtime_error" for t in report["trials"]):
            return 2
        return int(not report["accepted"])
    if action == "census":
        from .census import run

        run(args.out, args.workers)
        results = (args.out / "progress.jsonl").read_text(encoding="utf8").splitlines()
        return 2 if any(json.loads(line)["status"] == "runtime_error" for line in results) else 0
    from .calibration import audit, check

    result = audit(args.archive, args.out) if action == "audit" else check(args.archive)
    print(json.dumps(result["counts"]))
    return int(not result["accepted"])
