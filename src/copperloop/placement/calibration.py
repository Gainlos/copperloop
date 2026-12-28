"""Generate paired tasks, validate independent witnesses, then measure two equal budgets."""

import asyncio
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from multiprocessing import get_context
from pathlib import Path

from ..benchmark.runner import workspace
from ..board import read_board
from ..models import DEFAULT_MODEL, live_model
from ..real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES
from ..trial import kicad_version
from .board import current, move, prepare_board
from .controller import execute
from .dataset import Plan, TradeGoal
from .fixtures import HOLDOUT
from .generalization import ARCHIVE, recipes
from .generate import NAMES, generate
from .runner import Problem, plain, result
from .search import observation, solve_goal
from .study import save
from .trade import TARGET

DATASET = "placement-calibration-0.6.1"
SEED = 61
LIMIT = 5


def goal(name, compact, separate, spread, first=()):
    return TradeGoal(
        scope="global",
        objective=name,
        compact=compact,
        separate=separate,
        spread=spread,
        first=list(first),
    )


def teachers(task):
    """Disjoint from local controls. Check both orientations of the objective."""
    reverse = task.refs[::-1]
    return [
        goal("balanced", 4, 0.5, 1),
        goal("balanced", 0.5, 5, 2.5),
        goal("shortest", 5, 0.5, 0.5, reverse),
        goal("shortest", 0.5, 5, 1, reverse),
        goal("minimax", 3, 1, 2),
        goal("minimax", 1, 4, 3),
    ]


def baselines(task):
    c, s = (1, 0) if task.profile == "compact" else (0, 1)
    return [
        goal("shortest", 0, 0, 0),
        goal("balanced", 0, 0, 1),
        goal("shortest", 3 * c, 3 * s, 1),
        goal("minimax", 5 * c, 5 * s, 2, task.refs[::-1]),
    ]


def difficulty(rows):
    if len(rows) != 4:
        raise ValueError("Expected four local solver trials")
    count = sum(r["passed"] for r in rows)
    return "hard" if count < 2 else "medium" if count == 2 else "easy"


class Challenge(Problem):
    """Grade against fixed physical thresholds, without needing the original to pass."""

    def __init__(self, task, board, opens, folder):
        self.task = task
        self.project = folder / "before.kicad_pro"
        self.opens = opens
        self.base = move(board, task, task.initial())
        self.view = observation(self.base, task)
        self.reference = {}  # Trade scoring is absolute. No source measurements.

    def measure(self, folder, plan, search=None):
        record = self.submit(folder, plan)
        save(folder / "measurement.json", record)
        return dict(
            plan=record["plan"],
            checks=record["checks"],
            raw=record["trade"]["raw"],
            score=record["score"],
            passed=record["passed"],
            goal=search.model_dump(mode="json") if search else None,
        )

    def searches(self, folder, goals):
        rows = []
        for i, g in enumerate(goals, 1):
            try:
                plan = solve_goal(self.view, g, [])
            except ValueError as exc:
                if not str(exc).startswith("No free joint placement"):
                    raise
                rows.append(
                    dict(
                        plan=None,
                        checks={"placement": False},
                        raw=None,
                        score=0,
                        passed=False,
                        goal=g.model_dump(mode="json"),
                    )
                )
                continue
            rows.append(self.measure(folder / f"{i:02}", plan, g))
        return rows


def public(problem, seed):
    task = problem.task
    return plain(
        dict(
            dataset=DATASET,
            id=task.id,
            board=task.board,
            seed=seed,
            commit=PLACEMENT_SOURCES[task.board]["commit"],
            prompt=task.prompt,
            start=task.initial().model_dump(mode="json"),
            observation=problem.view,
        )
    )


def calibrate_one(task, folder, opens, seed):
    directory = folder / task.id
    directory.mkdir()
    item = dict(
        id=task.id,
        board=task.board,
        task=asdict(task),
        status="no_start",
        witness=None,
        local=[],
        transfer=[],
        difficulty=None,
    )
    if not task.start:
        return item
    source = read_board(folder / "unrouted.kicad_pcb")
    problem = Challenge(task, source, opens, folder)
    start = problem.measure(directory / "initial", task.initial())
    item["initial"] = start
    if (
        not all(
            start["checks"][k]
            for k in ("preserved", "window", "board_edge", "courtyards", "design_rules")
        )
        or start["passed"]
    ):
        return item | dict(status="invalid_start")
    # Admission cannot depend on the measured policies or any live agent outcomes.
    controls = [problem.measure(directory / "original", current(source, task))]
    controls.extend(problem.searches(directory / "teacher", teachers(task)))
    item["controls"] = controls
    best = max(range(len(controls)), key=lambda i: controls[i]["score"])
    if not controls[best]["passed"]:
        return item | dict(status="unverified")
    proof = problem.measure(directory / "witness", Plan.model_validate(controls[best]["plan"]))
    if (
        not proof["passed"]
        or proof["score"] != controls[best]["score"]
        or proof["raw"] != controls[best]["raw"]
    ):
        raise ValueError(f"Non-reproducible witness for {task.id}")
    local = problem.searches(directory / "local", baselines(task))
    history = recipes(task)
    transfer = problem.searches(
        directory / "transfer", [TradeGoal(scope="global", **r["goal"]) for r in history]
    )
    save(folder.parent / "tasks" / f"{task.id}.json", public(problem, seed))
    return item | dict(
        status="accepted",
        witness=proof,
        control_index=best,
        local=local,
        transfer=transfer,
        recipes=history,
        difficulty=difficulty(local),
    )


def summarize(cases):
    accepted = [c for c in cases if c["status"] == "accepted"]
    modes = {}
    for name in ("local", "transfer"):
        scores = [max(r["score"] for r in c[name]) for c in accepted]
        modes[name] = dict(
            passed=sum(s >= TARGET for s in scores),
            mean_best=round(sum(scores) / len(scores), 4) if scores else None,
        )
    return dict(
        total=len(cases),
        accepted=len(accepted),
        levels=dict(Counter(c["difficulty"] for c in accepted)),
        rejected=dict(Counter(c["status"] for c in cases if c["status"] != "accepted")),
        **modes,
    )


def compute(cases):
    new = [c for c in cases if c["id"] not in HOLDOUT]
    return dict(
        generated=summarize(new),
        legacy=summarize([c for c in cases if c["id"] in HOLDOUT]),
        boards={
            b: summarize([c for c in new if c["board"] == b])
            for b in sorted({c["board"] for c in new})
        },
    )


def run(root, cache, boards, seed, limit):
    if (
        type(seed) is not int
        or not 0 <= seed <= 2147483647
        or type(limit) is not int
        or not 1 <= limit <= 10
        or not isinstance(boards, list)
        or not boards
        or any(b not in tuple(NAMES) for b in boards)
        or len(boards) != len(set(boards))
    ):
        raise ValueError("Choose distinct boards, limit 1..10 and a non-negative 31-bit seed")
    (root / "tasks").mkdir()
    plan = dict(
        dataset=DATASET,
        seed=seed,
        limit=limit,
        boards=boards,
        target=TARGET,
        sources={b: PLACEMENT_SOURCES[b] for b in boards},
        development=ARCHIVE,
    )
    save(root / "protocol.json", plan)
    cases = []
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        pending = []
        for board in boards:
            folder = root / board
            folder.mkdir()
            source, opens = prepare_board(folder, cache, board)
            tasks = [t for t in HOLDOUT.values() if t.board == board]
            tasks.extend(generate(source, board, seed, limit))
            for t in tasks:
                pending.append(pool.submit(calibrate_one, t, folder, opens, seed))
        for job in pending:
            row = job.result()
            cases.append(row)
            save(root / row["board"] / row["id"] / "case.json", row)
            print(row["id"], row["status"], row["difficulty"] or "", flush=True)
    data = plain(dict(protocol=plan, kicad=kicad_version(), cases=cases, statistics=compute(cases)))
    save(root / "summary.json", data)
    return data


def arguments(actions):
    cmd = actions.add_parser(
        "calibrate", help="Generate and certify local tasks or reproduce a calibration"
    )
    cmd.add_argument("--board", choices=tuple(NAMES), action="append")
    cmd.add_argument(
        "--limit", type=int, help="Maximum generated circuit pairs per board (default 5)"
    )
    cmd.add_argument("--seed", type=int, help="Perturbation seed (default 61)")
    cmd.add_argument("--replay", type=Path, metavar="SUMMARY")
    solve = actions.add_parser("solve", help="Evaluate a public calibration task against KiCad")
    solve.add_argument("task", type=Path)
    modes = solve.add_mutually_exclusive_group()
    modes.add_argument(
        "--plan", type=Path, help="Grade a submitted JSON plan instead of using the rule planner"
    )
    modes.add_argument("--live", action="store_true", help="Authorize a paid DeepSeek run")
    solve.add_argument("--dsh", action="store_true")
    modes.add_argument(
        "--select", action="store_true", help="Select a recovery policy using other boards"
    )
    solve.add_argument(
        "--guard",
        action="store_true",
        help="Require cross-board evidence to switch away from full recovery",
    )
    solve.add_argument(
        "--recover",
        action="store_true",
        help="Split retries between a feedback-guided repair and a restart",
    )
    for p in (cmd, solve):
        p.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
        p.add_argument("--out", type=Path, default=Path("runs"))


def load_public(root, cache, doc):
    if (
        not isinstance(doc, dict)
        or doc.get("board") not in tuple(NAMES)
        or type(doc.get("seed")) is not int
    ):
        raise ValueError("Invalid public placement task")
    board, seed = doc["board"], doc["seed"]
    if not 0 <= seed <= 2147483647:
        raise ValueError("Invalid seed")
    source, opens = prepare_board(root, cache, board)
    tasks = [t for t in HOLDOUT.values() if t.board == board]
    tasks.extend(generate(source, board, seed, 10))
    for t in tasks:
        if t.id == doc.get("id") and t.start:
            problem = Challenge(t, source, opens, root)
            if public(problem, seed) == doc:
                return problem
    raise ValueError("Public task does not match the pinned geometry and generator")


def solve(args):
    if sum((args.recover, args.select, args.guard)) > 1:
        raise ValueError("Choose only one of --recover, --select or --guard")
    if (args.recover or args.guard) and args.plan:
        raise ValueError("A fixed plan cannot use recovery")
    if args.dsh and not args.live:
        raise ValueError("Use --dsh with --live")
    root = workspace(args.out)
    problem = load_public(root, args.cache, json.loads(args.task.read_bytes()))
    if args.plan:
        record = problem.submit(
            root / "submission", Plan.model_validate_json(args.plan.read_bytes())
        )
        row = result(problem.task.id, "submission", [record])
    else:
        mode = "hybrid" if args.live else "adaptive"
        model = live_model(DEFAULT_MODEL, dsh=args.dsh) if args.live else None
        outcome = asyncio.run(
            execute(
                root,
                problem,
                mode,
                model,
                recover=args.recover,
                select=args.select,
                guard=args.guard,
            )
        )
        suffix = next((f"-{k}" for k in ("recover", "select", "guard") if getattr(args, k)), "")
        row = result(problem.task.id, mode + suffix, *outcome)
    save(root / "result.json", row)
    print(f"{problem.task.id} {row['mode']} {row['score']} points, passed={row['passed']}")
    return 2 if row["error"] else 0


def main(args):
    if args.action == "solve":
        return solve(args)
    expected = None
    if args.replay:
        if any(v is not None for v in (args.board, args.limit, args.seed)):
            raise ValueError("Replay requires the original settings")
        expected = json.loads(args.replay.read_bytes())
        try:
            protocol = expected["protocol"]
            boards, seed, limit = protocol["boards"], protocol["seed"], protocol["limit"]
        except (KeyError, TypeError) as exc:
            raise ValueError("Invalid calibration archive") from exc
    else:
        boards = args.board or ["rp2040", "orbit"]  # Preserve the v0.6.1 default split.
        seed = SEED if args.seed is None else args.seed
        limit = LIMIT if args.limit is None else args.limit
    root = workspace(args.out)
    data = run(root, args.cache, boards, seed, limit)
    if expected is not None:
        if expected != data:
            raise ValueError("Calibration replay mismatch")
        print(f"Matched {len(data['cases'])} cases")
    from .calibration_report import render

    render(root, data)
    return 0
