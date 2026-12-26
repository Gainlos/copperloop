"""Repeated placement trials. One isolated worker per brief, one fresh pool per call."""

import asyncio
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
from multiprocessing import get_context
from pathlib import Path
from time import monotonic

from ..benchmark.runner import workspace
from ..models import DEFAULT_MODEL, live_model
from ..real.sources import DEFAULT_CACHE
from ..trial import kicad_version
from .board import prepare_board
from .dataset import LIMIT, TRADE
from .memory import LIVE, MIN_SEED_SCORE, PAIRS, Portfolio, build_memory
from .runner import Problem, result
from .trade import TARGET
from .transfer import PIN, import_plans, replay_policy
from .transfer_agent import execute

DATASET = "placement-study-0.5.8"
ORDERS = tuple(permutations(LIVE))
REPEATS = (6, 12, 18, 24, 30)


def schedule(key, repeats):
    """Rotate through every order, offsetting the starting order by task."""
    offset = list(TRADE).index(key)
    for i in range(repeats):
        order = ORDERS[(i + offset) % len(ORDERS)]
        for position, mode in enumerate(order, 1):
            yield i + 1, position, mode


def protocol(keys, repeats, version, model):
    return dict(
        dataset=DATASET,
        source=PIN,
        history_dataset=version,
        model=model,
        tasks=list(keys),
        repeats=repeats,
        modes=list(LIVE),
        minimum=MIN_SEED_SCORE,
        target=TARGET,
        limit=LIMIT,
        order={k: [list(s) for s in schedule(k, repeats)] for k in keys},
    )


def save(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def compact(row, repeat, position, pool):
    attempts = []
    for a in row["attempts"]:
        attempts.append(
            dict(
                decision=a["decision"],
                candidate_id=a.get("candidate_id"),
                plan=a["plan"],
                checks=a["checks"],
                raw=a["trade"]["raw"],
                score=a["score"],
            )
        )
    return dict(
        case=row["case"],
        repeat=repeat,
        position=position,
        mode=row["mode"],
        attempts=attempts,
        selected=row.get("selected"),
        error=row["error"],
        score=row["score"],
        passed=row["passed"],
        usage=row["usage"],
        candidates=[item["id"] for item in pool.ranked()],
    )


def worker(*params):
    return asyncio.run(run_case(*params))


async def run_case(folder, cache, key, seeds, plan, dsh, original):
    folder.mkdir()
    model = live_model(plan["model"], dsh=dsh) if original is None else None
    source, opens = prepare_board(folder, cache)
    problem = Problem(folder, TRADE[key], source, opens)
    start = monotonic()
    audit = build_memory(problem, folder / "history", seeds)
    inputs = problem.evidence() | dict(
        history=dict(source=PAIRS[key], audit=audit, ranked=Portfolio(problem.task, audit).ranked())
    )
    seconds = round(monotonic() - start, 2)
    save(folder / "input.json", inputs)
    rows = []
    for index, (repeat, position, mode) in enumerate(schedule(key, plan["repeats"])):
        trial = folder / f"R{repeat:02}" / mode
        trial.mkdir(parents=True)
        pool = Portfolio.for_policy(problem.task, audit, mode)
        if original is None:
            outcome = await execute(trial, problem, pool, model)
        else:
            recorded = original[index]
            records, _, _ = replay_policy(problem, trial, pool, recorded)
            # Network failures and billing data are observations, never replayed.
            outcome = records, recorded["error"], recorded["usage"]
        full = result(key, mode, *outcome)
        row = compact(full, repeat, position, pool)
        save(trial / "result.json", full)
        save(trial / "trial.json", row)
        rows.append(row)
        print(
            f"{key} R{repeat:02} #{position} {mode} {row['score']} {row['error'] or ''}", flush=True
        )
    return inputs, seconds, rows


def collect(root, cache, plan, seeds, dsh=False, prior=None):
    save(root / "protocol.json", plan)
    data = dict(protocol=plan, kicad=kicad_version(), inputs={}, preparation_seconds={}, trials=[])
    with ProcessPoolExecutor(max_workers=len(seeds), mp_context=get_context("spawn")) as jobs:
        pending = {
            key: jobs.submit(
                worker,
                root / key,
                cache,
                key,
                items,
                plan,
                dsh,
                prior[key] if prior is not None else None,
            )
            for key, items in seeds.items()
        }
        for key, job in pending.items():
            inputs, seconds, rows = job.result()
            data["inputs"][key] = inputs
            data["preparation_seconds"][key] = seconds
            data["trials"].extend(rows)
    save(root / "summary.json", data)
    return data


def arguments(actions):
    cmd = actions.add_parser("study", help="Preview or run a balanced placement memory study")
    cmd.add_argument("--history", type=Path, required=True)
    cmd.add_argument("--case", choices=TRADE, action="append", default=[])
    cmd.add_argument("--repeats", type=int, choices=REPEATS, default=6)
    cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument(
        "--live", action="store_true", help="Run paid model trials. Default prints the schedule."
    )
    cmd.add_argument("--model", help=f"Default {DEFAULT_MODEL}")
    cmd.add_argument(
        "--dsh", action="store_true", help="Use local DeepSeek credentials with --live"
    )
    analyze = actions.add_parser(
        "analyze", help="Recompute statistics from a placement study offline"
    )
    analyze.add_argument("summary", type=Path)
    analyze.add_argument("--out", type=Path, default=Path("runs"))


def run(args):
    keys = list(dict.fromkeys(args.case)) or list(TRADE)
    version, seeds = import_plans(args.history, keys)
    plan = protocol(keys, args.repeats, version, args.model or DEFAULT_MODEL)
    count = len(keys) * args.repeats * len(LIVE)
    print(f"{count} model trials, up to {LIMIT * count} placements", flush=True)
    if not args.live:
        if args.dsh or args.model:
            raise ValueError("Add --live to authorize model access")
        print(json.dumps(plan, indent=2))
        return 0
    root = workspace(args.out)
    data = collect(root, args.cache, plan, seeds, args.dsh)
    from .study_report import render

    render(root, data)
    return 2 if any(row["error"] for row in data["trials"]) else 0


def review(args, archive):
    from .study_report import render
    from .study_verify import validate

    seeds, prior = validate(archive)
    root = workspace(args.out)
    if args.action == "analyze":
        render(root, archive)
        return 0
    actual = collect(root, args.cache, archive["protocol"], seeds, prior=prior)
    matched = sum(
        a == b and actual["inputs"][a["case"]] == archive["inputs"][a["case"]]
        for a, b in zip(actual["trials"], archive["trials"], strict=True)
    )
    render(root, actual)
    print(f"Matched {matched}/{len(actual['trials'])} study trials")
    return int(matched != len(actual["trials"]))
