"""Public contract and local commands for protected extensions."""

import json
from pathlib import Path

from ..functional.grade import write_json
from ..receivers.artifacts import prepare
from .electrical import constraints
from .grade import evaluate
from .spec import DIRECTIONS, ORDERS, PROTOCOL, SIGNAL, WIDTH


def export(order, root, out):
    if out.resolve().is_relative_to((root / order.project.family).resolve()):
        raise ValueError("Keep the source project read-only")
    out.mkdir(exist_ok=False, parents=True)
    board = prepare(order.project, root, out / "project")
    write_json(
        out / "requirements.json",
        dict(
            task=order.key,
            protocol=PROTOCOL,
            project_sha256=order.project.source["digest"],
            pcb=board.relative_to(out).as_posix(),
            rail=order.rail,
            rail_v=order.volts,
            ground="GND",
            intermediate=SIGNAL,
            heading=DIRECTIONS,
            width_mm=WIDTH,
            bench=constraints(order),
        ),
    )
    write_json(out / "patch.json", {})
    (out / "instruction.md").write_text(instruction(order), encoding="utf8")


def instruction(order):
    return f"""# {order.key} · Power indicator

Fit one series resistor R910 and a polarized LED D910 to the front of the supplied PCB.
Connect the branch from {order.rail} (assume {order.volts} V) to GND. Preserve existing
parts and routing. Inspect the local KiCad files. Only patch.json is submitted. The host
builds the schematic and PCB from your patch and checks them in KiCad. Submit once.

Use one JSON object under 8193 bytes with exactly these fields.

- resistor and led are exact catalogue keys in requirements.json. Meet the lot size,
  on-current window, off-current limit, shorted-LED supply limit, resistor power and
  forward orientation. The local circuit uses an ideal supply and a diode with saturation
  is_a, emission coefficient n and internal series_ohm. Check nominal values and all
  combinations of both extremes of rail, resistance and saturation. Off uses fixed off_v.
  Short replaces the LED with a wire. Stock and test conditions are hypothetical.
- place maps R910 and D910 to [x,y,heading] each. Use absolute KiCad millimetres, positive
  y down, each coordinate in [1,400] with at most six decimals. The heading points from
  pad 1 to pad 2 on R910 and from pad 2 (A) to pad 1 (K) on D910. Each pad center is
  1 mm from the component center. Pads are 1.2 by 1.4 mm along and across the heading.
  Reserve a 3.6 by 2 mm rectangle for each component. Keep these apart, over 0.1 mm from
  existing front assembly envelopes, with placements and paths inset 0.6 mm from the edge.
- reverse is a boolean swapping D910 pin assignments when true.
- paths is an array of three polylines in order. Join an existing front-accessible
  {order.rail} pad center to R910.1, R910.2 to the LED on {SIGNAL}, and the remaining LED
  pad to an existing front-accessible GND pad center. Each polyline is a list of 2 to 17
  [x,y] vertices, straight or 45° steps at least 0.01 mm in max norm. An empty list leaves
  that path open. Use up to 42 mm combined on F.Cu at {WIDTH} mm width. No vias.

The empty object retains the starting project. Keep original assets local.
"""


def arguments(cmd):
    group = cmd.add_parser("indicator", help="Add a nonlinear indicator branch to a protected PCB")
    actions = group.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("list", "Show the public project cohort"),
        ("export", "Prepare the participant's local project and bench specification"),
        ("grade", "Apply one submitted patch to the original project and grade it"),
        ("controls", "Run the three-board study including isolated faults"),
        ("audit", "Recheck the physical evidence and regenerate numerical results offline"),
        ("check", "Validate a compact study offline"),
    ):
        p = actions.add_parser(action, help=help_text)
        if action in ("grade", "export"):
            p.add_argument("task", choices=ORDERS)
        if action == "grade":
            p.add_argument("patch", type=Path)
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
        for b in ORDERS.values():
            print(b.key, b.project.family, b.rail, b.volts)
        return 0
    if args.action == "export":
        export(ORDERS[args.task], args.demos, args.out)
        return 0
    if args.action == "grade":
        r = evaluate(ORDERS[args.task], args.demos, args.patch, args.out)
        print(json.dumps({k: r.get(k) for k in ("task", "status", "reason", "passed")}))
        return {"pass": 0, "runtime_error": 2}.get(r["status"], 1)
    if args.action == "controls":
        from .study import run

        return run(args.demos, args.out, args.workers)
    from .audit import audit, check

    result = audit(args.archive, args.out) if args.action == "audit" else check(args.archive)
    print(
        json.dumps(
            {
                k: result[k]
                for k in ("accepted", "passes", "counts", "measurements", "disagreements")
            }
        )
    )
    return int(not result["accepted"])
