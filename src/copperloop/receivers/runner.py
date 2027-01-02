"""One-shot controls and portable submissions on four paired local projects."""

import json
from pathlib import Path

from ..functional.grade import write_json
from .artifacts import prepare
from .grade import evaluate
from .spec import BOARDS


def export(bench, root, out):
    if out.resolve().is_relative_to((root / bench.family).resolve()):
        raise ValueError("Keep the example project read-only")
    out.mkdir(exist_ok=False, parents=True)
    prepare(bench, root, out / "project")
    write_json(out / "requirements.json", bench.public())
    write_json(out / "changes.json", {})
    (out / "instruction.md").write_text(
        f"# {bench.key}\n\n{bench.circuit.brief}\n\n"
        "Inspect the local KiCad files and the port and load definitions in requirements.json. "
        "OUT means the indicated receiver port, VIN the driven source and GND the common return. "
        "Only the passive series and shunt network at each designated port is in scope. "
        "Use series_R between each driven node and its receiver. Use shunt_R or shunt_C for "
        "branches between the receiver and ground. Stock values are in ohms and farads. "
        "Each driven node is an ideal test source. Replace every external device with the "
        "specified bench load. Preserve unrelated circuitry. This is a hypothetical fixture.\n\n"
        "Submit changes.json once, as a flat JSON object mapping changed component references "
        "to the exact stock labels shown in requirements.json. Values absent from this object "
        "retain their original ratings. Every current, voltage and part-count constraint must "
        "pass. Only changes.json is collected. The independent evaluator applies the substitutions "
        "to private copies of the schematic and PCB. Keep all source assets local.\n",
        encoding="utf8",
    )


def arguments(cmd):
    group = cmd.add_parser(
        "receivers", help="Evaluate controlled receiver networks across four local PCB projects"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("list", "Show the public project cohort"),
        ("export", "Prepare the participant's local project and bench specification"),
        ("grade", "Apply one submitted change set to the original project and grade it"),
        ("controls", "Run the four-board study including isolated faults"),
        ("audit", "Recheck the physical evidence and regenerate numerical results offline"),
        ("check", "Validate a compact study offline"),
    ):
        p = actions.add_parser(action, help=help_text)
        if action in ("grade", "export"):
            p.add_argument("task", choices=BOARDS)
        if action == "grade":
            p.add_argument("changes", type=Path)
        if action == "controls":
            p.add_argument("--workers", choices=(1, 2), type=int, default=1)
        if action in ("export", "grade", "controls"):
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if action in ("audit", "check"):
            p.add_argument("archive", type=Path)
        if action not in ("list", "check"):
            p.add_argument("--out", type=Path, required=True)


def main(args):
    if args.action == "list":
        for b in BOARDS.values():
            print(b.key, b.family, b.circuit.brief)
        return 0
    if args.action == "export":
        export(BOARDS[args.task], args.demos, args.out)
        return 0
    if args.action == "grade":
        r = evaluate(BOARDS[args.task], args.demos, args.changes, args.out)
        print(
            json.dumps({k: r.get(k) for k in ("task", "status", "reason", "gates", "worst_margin")})
        )
        return {"pass": 0, "runtime_error": 2}.get(r["status"], 1)
    if args.action == "controls":
        from .cohort import run

        return run(args.demos, args.out, args.workers)
    from .audit import audit, check

    result = audit(args.archive, args.out) if args.action == "audit" else check(args.archive)
    print(
        json.dumps(
            {k: result[k] for k in ("accepted", "passes", "counts", "probes", "distinct_designs")}
        )
    )
    return int(not result["accepted"])
