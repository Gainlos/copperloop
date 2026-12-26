"""Compare isolated cold and warm candidate pools on the paired placement briefs."""

import json
from pathlib import Path
from time import monotonic

from ..benchmark.runner import workspace
from ..models import DEFAULT_MODEL
from ..policies import checkpoint, select_policies
from ..real.sources import DEFAULT_CACHE, SOURCES
from ..trial import kicad_version
from .adaptive import maybe_retrieve
from .board import prepare_board
from .controller import MODES
from .dataset import LIMIT, TRADE
from .memory import (
    COLD,
    LIVE,
    PAIRS,
    POLICIES,
    Decision,
    Portfolio,
    build_memory,
    validate_seeds,
)
from .runner import DATASET as BASE_DATASET
from .runner import Problem, aggregate, load_replay, plain, result
from .transfer_agent import execute

DATASET = "placement-transfer-0.5.7"
PIN = SOURCES["stm32"]["commit"]
ALLOWED = {BASE_DATASET: MODES, DATASET: COLD}


def arguments(actions):
    cmd = actions.add_parser(
        "transfer", help="Compare planners with and without opposite-objective history"
    )
    cmd.add_argument(
        "--history", type=Path, required=True, help="Completed v0.5.6 placement or transfer summary"
    )
    cmd.add_argument("--case", choices=TRADE, action="append", default=[])
    cmd.add_argument("--mode", choices=(*POLICIES, "all"), default="all")
    cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument("--live", action="store_true", help="Include DeepSeek policies")
    cmd.add_argument("--model", help=f"Default {DEFAULT_MODEL}")
    cmd.add_argument(
        "--dsh", action="store_true", help="Use local DeepSeek credentials with --live"
    )


def import_plans(path, keys):
    """Ignore controls and stored measurements. Warm results never become history."""
    try:
        raw = json.loads(path.read_bytes())
        version = raw["dataset"]
        if raw["source"] != PIN or version not in ALLOWED:
            raise ValueError("Expected a compatible pinned placement history")
        allowed = ALLOWED[version]
        if version == BASE_DATASET:
            load_replay(path)
        else:
            validate_archive(raw)
        seeds = {}
        for key in keys:
            peer = PAIRS[key]
            proposals = [
                dict(case=peer, mode=row["mode"], attempt=n, plan=a["plan"])
                for row in raw["cases"]
                if row["case"] == peer and row["mode"] in allowed
                for n, a in enumerate(row["attempts"], 1)
            ]
            if not proposals:
                raise ValueError(f"No independent history for {peer} to use on {key}")
            seeds[key] = validate_seeds(TRADE[key], proposals, allowed)
        return version, seeds
    except (TypeError, KeyError, AttributeError) as exc:
        raise ValueError("Invalid candidate history") from exc


def metrics(rows):
    stats = aggregate(rows, POLICIES)
    for mode, s in stats.items():
        items = [r for r in rows if r["mode"] == mode]
        choices = [a["decision"] for r in items for a in r["attempts"]]
        s["copies"] = sum(d["method"] == "reuse" for d in choices)
        s["history_refinements"] = sum(
            d["method"] == "refine" and d["candidate_id"].startswith("H") for d in choices
        )
        s["global_searches"] = sum(d["method"] == "global" for d in choices)
    return stats


def validate_archive(data):
    """Bound all case IDs, modes and decisions before creating any replay folders."""
    try:
        version = data["history_dataset"]
        if data["dataset"] != DATASET or data["source"] != PIN or version not in ALLOWED:
            raise ValueError("Incompatible transfer evidence")
        if not 1 <= len(data["cases"]) <= len(POLICIES) * len(TRADE):
            raise ValueError("Unexpected transfer result count")
        prior = {}
        for row in data["cases"]:
            key, mode = row["case"], row["mode"]
            if key not in TRADE or mode not in POLICIES or mode in prior.get(key, {}):
                raise ValueError("Unknown or duplicate transfer result")
            attempts = row["attempts"]
            if row["error"] or not 1 <= len(attempts) <= LIMIT:
                raise ValueError("Expected completed transfer runs within budget")
            for a in attempts:
                choice = Decision.model_validate(a["decision"])
                if choice.goal:
                    choice.goal.check(TRADE[key].refs)
                if choice.candidate_id and choice.candidate_id.startswith("H") and mode in COLD:
                    raise ValueError("Cold policy cannot use prior candidates")
            prior.setdefault(key, {})[mode] = row
        if set(prior) != set(data["inputs"]) or metrics(data["cases"]) != data["metrics"]:
            raise ValueError("Inconsistent transfer totals or inputs")
        seeds = {}
        for k in prior:
            items = [e["seed"] for e in data["inputs"][k]["history"]["audit"]]
            if not items:
                raise ValueError("Missing candidate history")
            seeds[k] = validate_seeds(TRADE[k], items, ALLOWED[version])
        return prior, seeds
    except (TypeError, KeyError, AttributeError) as exc:
        raise ValueError("Invalid transfer evidence") from exc


def replay_policy(problem, folder, pool, prior):
    records = []
    for i, a in enumerate(prior["attempts"], 1):
        maybe_retrieve(pool, prior, i - 1)
        choice = Decision.model_validate(a["decision"])
        records.append(pool.submit(problem, folder / f"{i:02}", choice, records))
    maybe_retrieve(pool, prior, len(records))
    return records, None, None


async def run(args, archive=None):
    modes, model = select_policies(args, POLICIES, LIVE)
    if archive is not None:
        prior, seeds = validate_archive(archive)
        version = archive["history_dataset"]
    else:
        prior = {}
        keys = list(dict.fromkeys(args.case)) or list(TRADE)
        version, seeds = import_plans(args.history, keys)
    root = workspace(args.out)
    data = dict(
        dataset=DATASET,
        history_dataset=version,
        source=PIN,
        action=args.action,
        kicad=kicad_version(),
        model=(args.model or DEFAULT_MODEL) if model else None,
        inputs={},
        cases=[],
        preparation_seconds={},
    )
    source, opens = prepare_board(root, args.cache)
    for key, seed_list in seeds.items():
        problem = Problem(root / key, TRADE[key], source, opens)
        start = monotonic()
        audit = build_memory(problem, root / key / "history", seed_list)
        initial = Portfolio(problem.task, audit).ranked()
        data["preparation_seconds"][key] = round(monotonic() - start, 2)
        data["inputs"][key] = problem.evidence() | dict(
            history=dict(audit=audit, ranked=initial, source=PAIRS[key])
        )
        print(
            f"{key} · {len(initial)} eligible candidates from {PAIRS[key]} ({len(audit)} prior attempts)",
            flush=True,
        )
        for mode in prior.get(key, modes):
            folder = root / key / mode
            folder.mkdir(parents=True)
            pool = Portfolio.for_policy(problem.task, audit, mode)
            if archive is not None:
                original = prior[key][mode]
                outcome = replay_policy(problem, folder, pool, original)
            else:
                outcome = await execute(folder, problem, pool, model if mode in LIVE else None)
            row = result(key, mode, *outcome)
            row["candidates"] = pool.ranked()
            if archive is not None:
                row["match"] = data["inputs"][key] == archive["inputs"][key] and all(
                    original.get(k) == v for k, v in row.items() if k != "usage"
                )
            data["cases"].append(row)
            checkpoint(root, data, metrics)
            print(
                f"{key} · {mode} · {len(row['attempts'])} attempts · {row['score']} points"
                + (f" · {row['error']}" if row["error"] else ""),
                flush=True,
            )
    from .report import render

    render(root, plain(data))
    print(f"Report: {(root / 'index.html').as_uri()}")
    if archive is not None:
        count = sum(r["match"] for r in data["cases"])
        print(f"Matched {count}/{len(data['cases'])} transfer results")
        return int(count != len(data["cases"]))
    return 2 if any(r["error"] for r in data["cases"]) else 0
