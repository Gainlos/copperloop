"""Local work orders at a real board's sense terminal."""

import json
from pathlib import Path

from ..functional.grade import write_json
from .artifact import prepare
from .brief import TASKS, work_order
from .grade import evaluate


def arguments(cmd):
    group = cmd.add_parser(
        "sense", help="Local paired receiver exercises on a pinned KiCad demo project"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action, description in (
        ("list", "List the two paired receiver work orders"),
        ("export", "Copy the pinned project locally and supply a public brief"),
        ("grade", "Grade changed component labels using a private project copy"),
        ("validate", "Run the predeclared sample of native checks"),
        ("audit", "Reaudit original local verification evidence offline"),
        ("check", "Check the compact numerical validation archive offline"),
    ):
        parser = actions.add_parser(action, help=description)
        if action in ("export", "grade"):
            parser.add_argument("task", choices=TASKS)
        if action in ("export", "grade", "validate"):
            parser.add_argument(
                "--demos",
                type=Path,
                default=Path("/usr/share/kicad/demos"),
                help="Root of the KiCad demos tree with the original stickhub directory",
            )
        if action == "grade":
            parser.add_argument("changes", type=Path)
        if action == "validate":
            parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
        if action in ("audit", "check"):
            parser.add_argument("archive", type=Path)
        if action not in ("list", "check"):
            parser.add_argument("--out", type=Path, required=True)


def export(task, root, out):
    if out.resolve().is_relative_to((root / "stickhub").resolve()):
        raise ValueError("Keep the source project read-only")
    out.mkdir(parents=True, exist_ok=False)
    prepare(root, out / "project")
    write_json(out / "requirements.json", work_order(task))
    write_json(out / "changes.json", {})
    (out / "instruction.md").write_text(
        f"# {task.key}\n\n{task.brief}\n\n"
        "Inspect the supplied KiCad project. The physical port is U1 pin 41. "
        "Apply the work order in requirements.json to this local network. "
        "VIN denotes the driven +5V rail and OUT is the voltage at that pin. "
        "The current budget covers only this branch of the rail. "
        "Find the passive components connected to the port and submit changes.json. "
        "No schematic or board written by the participant is executed. The verifier "
        "applies the requested substitutions to its own copy of both artifacts, "
        "then reads back KiCad's saved result. You have one final submission.\n\n"
        "Local use only. Keep the source attribution and license in project/.\n",
        encoding="utf8",
    )


def main(args):
    if args.action == "list":
        for task in TASKS.values():
            print(task.key, task.brief)
        return 0
    if args.action == "export":
        export(TASKS[args.task], args.demos, args.out)
        return 0
    if args.action == "grade":
        r = evaluate(TASKS[args.task], args.demos, args.changes, args.out)
        print(json.dumps({k: r.get(k) for k in ("task", "status", "reason", "worst_margin")}))
        return {"pass": 0, "runtime_error": 2}.get(r["status"], 1)
    if args.action == "validate":
        from .validation import run

        return run(args.demos, args.out, args.workers)
    from .audit import audit, check

    report = audit(args.archive, args.out) if args.action == "audit" else check(args.archive)
    print(json.dumps(report["counts"]))
    return int(not report["accepted"])
