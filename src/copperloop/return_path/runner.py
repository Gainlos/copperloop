"""CLI for the reference-plane benchmark."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from sexpdata import ExpectClosingBracket, ExpectNothing, ExpectSExp, dumps

from ..benchmark.runner import workspace
from ..board import child, children, read_board
from ..eco.runner import write
from ..models import DEFAULT_MODEL, live_model
from ..trial import kicad_version
from .agent import Plan, observation
from .audit import statistics
from .fixtures import CASES, export, submit
from .report import render
from .study import replay, run
from .verifier import grade


def arguments(cmd):
    root = cmd.add_parser("return-path", help="Reference-plane support under an F.Cu signal")
    actions = root.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    panel = actions.add_parser(
        "calibrate",
        help="Compare two deterministic controls with the frozen v0.8.0 first submissions",
    )
    panel.add_argument("summary", type=Path, help="Original docs/return-path/summary.json")
    panel.add_argument(
        "--check", type=Path, help="Verify saved calibration offline instead of running KiCad"
    )
    panel.add_argument("--out", type=Path, default=Path("runs"))
    from ..real.sources import DEFAULT_CACHE

    real = actions.add_parser(
        "transfer", help="Rebuild v0.7.27 thermostat ECOs and inspect the two SMD links"
    )
    real.add_argument("summary", type=Path)
    real.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    real.add_argument("--out", type=Path, default=Path("runs"))
    for name in ("run", "report", "replay", "export", "grade"):
        parser = actions.add_parser(name)
        parser.add_argument("--out", type=Path, default=Path("runs"))
        if name in ("export", "grade"):
            parser.add_argument("--case", choices=CASES, required=True)
        if name == "grade":
            source = parser.add_mutually_exclusive_group(required=True)
            source.add_argument(
                "--board", type=Path, help="Route CLK only on a fresh exported board"
            )
            source.add_argument(
                "--waypoints", type=Path, help="JSON intermediate points, without endpoints"
            )
        if name in ("report", "replay"):
            parser.add_argument("summary", type=Path)
        if name == "run":
            parser.add_argument("--case", dest="cases", action="append", choices=CASES)
            parser.add_argument("--model", help="Also run an open waypoint planner")
            parser.add_argument(
                "--dsh", action="store_true", help="Run DeepSeek using local dsh credentials"
            )


def property_ids(board):
    """KiCad creates these empty attributes with fresh IDs on each export."""
    for fp in children(board, "footprint"):
        key = child(fp, "uuid")[1]
        for prop in children(fp, "property"):
            if prop[1] in ("Value", "Datasheet", "Description") and prop[2] == "":
                yield (key, prop[1]), child(prop, "uuid")


def import_board(before, submitted, dest):
    if submitted.stat().st_size > 1_000_000:
        raise ValueError("Expected a small coupon board")
    expected = dict(property_ids(read_board(before)))
    try:
        board = read_board(submitted)
        seen = set()
        for key, field in property_ids(board):
            _, uid = field
            if not isinstance(uid, str) or UUID(uid).version != 4 or uid in seen:
                raise ValueError("Invalid generated property ID")
            seen.add(uid)
            if key in expected:
                field[1] = expected[key][1]
    except (
        ExpectClosingBracket,
        ExpectNothing,
        ExpectSExp,
        AssertionError,
        IndexError,
        TypeError,
        RecursionError,
    ) as exc:
        raise ValueError("Invalid KiCad coupon") from exc
    dest.write_text(dumps(board), encoding="utf-8")


def single(args, root):
    kicad_version()
    case = CASES[args.case]
    before = export(case, root)
    write(root / "observation.json", observation(case))
    if args.action == "export":
        print(before)
        return 0
    path = root / "submission.kicad_pcb"
    if args.waypoints:
        plan = Plan.model_validate_json(args.waypoints.read_bytes())
        submit(before, path, plan.points())
    else:
        import_board(before, args.board, path)
    result = grade(before, path, root)
    write(root / "grade.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "plane"}, indent=2))
    return 0 if result["passed"] else 1


def calibration_command(args, root):
    from .calibration import calibrate, check_calibration
    from .report import render_calibration

    # A replay of a particular public model panel, not a fresh model run.
    raw = args.summary.read_bytes().replace(b"\r\n", b"\n")
    if (
        sha256(raw).hexdigest()
        != "e820ecbe09be2218d848c3a5b5666ddac395d2a33d13976ece44e1accb788c6d"
    ):
        raise ValueError("Expected the frozen v0.8.0 return-path summary.json")
    data = json.loads(raw)
    result = calibrate(root, data) if args.check is None else json.loads(args.check.read_bytes())
    check_calibration(result, data)
    write(root / "calibration.json", result)
    render_calibration(root, data, result, offline=args.check is not None)
    return 0


def main(args):
    if args.action == "list":
        for key, case in CASES.items():
            print(key, case.title)
        return 0
    root = workspace(args.out)
    if args.action == "calibrate":
        return calibration_command(args, root)
    if args.action == "transfer":
        from .transfer import transfer

        transfer(args.summary, root, args.cache)
        return 0
    if args.action in ("export", "grade"):
        return single(args, root)
    if args.action == "run":
        identifier = args.model or (DEFAULT_MODEL if args.dsh else None)
        model = live_model(identifier, dsh=args.dsh) if identifier else None
        keys = list(dict.fromkeys(args.cases or CASES))
        data = asyncio.run(run(root, keys, model, identifier))
    else:
        data = json.loads(args.summary.read_bytes())
    stats = statistics(data)
    if args.action == "replay":
        replay(root, data)
    print(json.dumps(stats, indent=2))
    write(root / "statistics.json", stats)
    render(root, data, stats)
    return 0
