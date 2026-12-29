"""CLI for exporting, grading and replaying local engineering changes."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sexpdata import dumps

from ..benchmark.runner import workspace
from ..board import child, children, read_board, refill
from ..models import DEFAULT_MODEL
from ..placement.board import current
from ..real.dataset import error_counts
from ..real.edit import prepare
from ..real.sources import DEFAULT_CACHE, copy_rules, read_source
from ..trial import kicad_version
from .dataset import ORDERS, VERSION
from .paired.midi import ALL_PAIRS, HOLDOUTS
from .paired.orders import PAIRS, PROTOCOL
from .paired.protocols import ACTIONS
from .verifier import grade, locked


def arguments(commands):
    parser = commands.add_parser("eco", help="Evaluate local changes on fully routed boards")
    actions = parser.add_subparsers(dest="action", required=True)
    for action in (
        "list",
        "export",
        "grade",
        "verify",
        "replay",
        "report",
        "run",
        "study",
        "preflight",
        "guard",
        "challenge",
        "practice",
        "cooperate",
        "handoff",
        "transfer",
        "recover",
        "referee",
        "consistency",
        "factorial",
        *ACTIONS,
    ):
        cmd = actions.add_parser(action)
        if action in ("factorial", "consistency", "report", "replay"):
            cmd.add_argument(
                "--baseline",
                type=Path,
                default=Path("docs/eco/referee/summary.json"),
                help="First round of anonymous decisions",
            )
        if action in ("consistency", "factorial"):
            n = 36 if action == "consistency" else 18
            cmd.add_argument(
                "--live", action="store_true", help=f"Run {n} more billable DeepSeek requests"
            )
            cmd.add_argument("--dsh", action="store_true", help="Read local dsh credentials")
        if action in ("factorial", "consistency", "referee", "report", "replay"):
            cmd.add_argument(
                "--audit-jobs",
                type=int,
                choices=range(1, 5),
                default=4,
                help="Independent board workers for paired ECO archive checks (default 4)",
            )
            cmd.add_argument(
                "--panel",
                type=Path,
                default=Path("docs/eco/translate/summary.json"),
                help="Frozen v0.7.16 panel for the ECO referee",
            )
        if action == "referee":
            cmd.add_argument("--live", action="store_true", help="Make 18 billable DeepSeek calls")
            cmd.add_argument("--model", default=DEFAULT_MODEL)
            cmd.add_argument("--dsh", action="store_true", help="Read local dsh credentials")
        if action == "recover" or action in ACTIONS:
            cmd.add_argument(
                "--case",
                choices=ALL_PAIRS
                if action in ("translate", "bilateral")
                else HOLDOUTS
                if action == "holdout"
                else PAIRS,
                dest="cases",
                action="append",
            )
            cmd.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
        elif action == "transfer":
            cmd.add_argument("--case", choices=["E11", "E12"], dest="cases", action="append")
        elif action == "cooperate":
            cmd.add_argument("--case", choices=["E10"], default="E10")
        elif action == "practice":
            cmd.add_argument("--case", choices=ALL_PAIRS, required=True)
        elif action in ("export", "grade"):
            cmd.add_argument("--case", choices=ORDERS | ALL_PAIRS, required=True)
        elif action in ("list", "challenge"):
            cmd.add_argument(
                "--case",
                dest="cases",
                choices=PAIRS if action == "challenge" else ORDERS | ALL_PAIRS,
                action="append",
            )
        elif action in ("verify", "run", "study", "preflight", "guard"):
            cmd.add_argument("--case", dest="cases", choices=ORDERS, action="append")
        elif action in ("report", "replay", "handoff"):
            cmd.add_argument("summary", type=Path)
        if action in ("challenge", "cooperate", "transfer"):
            cmd.add_argument(
                "--live", action="store_true", help="Also run billable DeepSeek sessions"
            )
        if action in ("study", "preflight", "guard", "challenge", "cooperate", "transfer"):
            cmd.add_argument("--repeats", type=int, choices=range(2, 9), default=4)
            cmd.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
        if action in ("run", "study", "preflight", "guard", "challenge", "cooperate", "transfer"):
            cmd.add_argument("--model", default=DEFAULT_MODEL)
            cmd.add_argument("--dsh", action="store_true", help="Read local dsh credentials")
        if action == "guard":
            cmd.add_argument(
                "--repair",
                action="store_true",
                help="Correct five pinned historical proposals with two new decisions each",
            )
        if action == "grade":
            cmd.add_argument("--board", type=Path, required=True)
            cmd.add_argument(
                "--review", metavar="FROZEN_NET", help="Submit a no-change conflict decision"
            )
        if action != "list":
            cmd.add_argument("--out", type=Path, default=Path("runs"))
        if action not in ("list", "report"):
            cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)


def write(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )


def stabilize_properties(source, upstream):
    """KiCad synthesizes missing property UUIDs on import of older ORBIT files."""
    changed = False
    for fp in children(source, "footprint"):
        for i, prop in enumerate(children(fp, "property")):
            uid = child(prop, "uuid")
            if uid[1].encode() not in upstream:
                key = f"copperloop/eco/{child(fp, 'uuid')[1]}/{prop[1]}/{i}"
                uid[1] = str(uuid5(NAMESPACE_URL, key))
                changed = True
    return changed


def prepare_source(order, folder, cache):
    if error_counts(prepare(folder, order.board, cache)) != (0, 0):
        raise ValueError("Source must be connected and DRC clean")
    before = folder / "before.kicad_pcb"
    source = read_board(before)
    if order.board == "orbit" and stabilize_properties(
        source, read_source(order.board, cache)[".kicad_pcb"]
    ):
        before.write_text(dumps(source) + "\n", encoding="utf-8")
        if error_counts(refill(before)) != (0, 0):
            raise ValueError("Unexpected effects of stabilizing properties")
        source = read_board(before)
    return before, source


def export(order, folder, cache):
    before, source = prepare_source(order, folder, cache)
    if current(source, order.placement).placements[0] != order.start or (
        (order.locked_segment or order.frozen_net) and not locked(source, order)
    ):
        raise ValueError("Source does not match the work order")
    write(folder / "order.json", order.public())
    return before


def calibrate(key, root, cache):
    from .controls import MODES, propose

    order = ORDERS[key]
    folder = root / key
    folder.mkdir()
    before = export(order, folder, cache)
    source = read_board(before)
    rows = []
    for mode in MODES:
        sub = folder / mode
        sub.mkdir()
        candidate, review = propose(source, order, mode)
        submitted = sub / "submission.kicad_pcb"
        if candidate is source:
            submitted.write_bytes(before.read_bytes())
        else:
            submitted.write_text(dumps(candidate) + "\n", encoding="utf-8")
        copy_rules(before, submitted)
        row = dict(mode=mode, **grade(order, before, submitted, sub, review))
        write(sub / "result.json", row)
        rows.append(row)
    print(key, [(r["mode"], r["score"]) for r in rows], flush=True)
    return rows


def main(args):
    prior = None
    if args.action in ("report", "replay", "handoff"):
        prior = json.loads(args.summary.read_bytes())
        if not isinstance(prior, dict) or not prior:
            raise ValueError("Expected an ECO summary object")
    if args.action == "handoff" and prior.get("protocol") != "eco-search-0.7.6":
        raise ValueError("Expected an E10 search archive")
    if args.action == "factorial" or (prior and prior.get("protocol") == "eco-factorial-0.7.20"):
        from .paired.factorial import main as factorial

        return factorial(args, prior)
    if args.action == "consistency" or (
        prior and prior.get("protocol") == "eco-consistency-0.7.19"
    ):
        from .paired.consistency import main as consistency

        return consistency(args, prior)
    if args.action == "referee" or (prior and prior.get("protocol") == "eco-referee-0.7.18"):
        from .paired.referee import main as referee

        return referee(args, prior)
    if args.action in ACTIONS or (prior and prior.get("protocol") in ACTIONS.values()):
        from .paired.stress import main as compare

        return compare(args, prior)
    if args.action == "recover" or (prior and prior.get("protocol") == "eco-recovery-0.7.8"):
        from .paired.recovery import main as recover

        return recover(args, prior)
    if args.action == "transfer" or (prior and prior.get("protocol") == "eco-transfer-0.7.7"):
        from .paired.transfer import main as transfer

        return transfer(args, prior)
    if args.action == "cooperate" or (prior and prior.get("protocol") == "eco-search-0.7.6"):
        from .paired.study import main as cooperate

        return cooperate(args, prior)
    if (
        args.action == "challenge"
        or getattr(args, "case", None) in ALL_PAIRS
        or (prior and prior.get("protocol") == PROTOCOL)
    ):
        from .paired.runner import main as challenge_main

        return challenge_main(args, prior)
    if args.action in ("study", "preflight", "guard") or (
        prior
        and prior.get("protocol")
        in ("eco-ablation-0.7.2", "eco-preflight-0.7.3", "eco-guard-0.7.4")
    ):
        from .study import main as study_main

        return study_main(args, prior)
    if args.action == "run" or (prior and "protocol" in prior):
        from .planner import main as agent_main

        return agent_main(args, prior)
    if args.action == "list":
        for key in args.cases or (ORDERS | ALL_PAIRS):
            o = (ORDERS | ALL_PAIRS)[key]
            print(key, o.board, o.public()["prompt"])
        return 0
    root = workspace(args.out)
    if args.action in ("grade", "export"):
        order = ORDERS[args.case]
        before = export(order, root, args.cache)
        if args.action == "export":
            return 0
        row = grade(order, before, args.board, root, args.review)
        write(root / "result.json", row)
        failed = [k for k, v in row["checks"].items() if not v]
        verdict = "passed" if row["passed"] else "failed " + ", ".join(failed)
        print(f"{order.id} {row['score']} points, {verdict}")
        return 0 if row["passed"] else 1

    from .report import report

    if prior:
        report(root, prior, validate_only=args.action == "replay")
        if args.action == "report":
            return 0
    keys = list(prior["orders"]) if prior else list(dict.fromkeys(args.cases or ORDERS))
    with ProcessPoolExecutor(max_workers=min(4, len(keys))) as pool:
        jobs = [pool.submit(calibrate, k, root, args.cache) for k in keys]
        rows = [r for j in jobs for r in j.result()]
    data = dict(
        dataset=VERSION,
        kicad=kicad_version(),
        orders={k: ORDERS[k].public() for k in keys},
        rows=rows,
    )
    write(root / "summary.json", data)
    if prior and rows != prior["rows"]:
        print("ECO replay mismatch")
        return 1
    report(root, data)
    for key in keys:
        trials = [r for r in rows if r["case"] == key]
        if not any(r["passed"] for r in trials) or any(
            r["passed"] and r["mode"] == "noop" for r in trials
        ):
            print(f"{key} requires a passing control and a failing unchanged submission")
            return 1
    return 0
