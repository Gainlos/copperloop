"""Check the scheduled block design and reconstruct the scoring inputs offline."""

from math import isfinite

from . import generalization as cross
from .adaptive import AdaptivePool, maybe_retrieve, pool_for
from .dataset import LIMIT, TRADE, Plan
from .fixtures import HOLDOUT
from .memory import PAIRS, Decision, Portfolio, identity, validate_seeds
from .study import ADAPTIVE, ADAPTIVE_REPEATS, REPEATS, protocol, schedule
from .trade import SCALES, TARGET, evaluate, scales
from .transfer import ALLOWED

LEGAL = ("preserved", "window", "board_edge", "courtyards", "design_rules")
CHECKS = {*LEGAL, "proximity", "routable", "route_budget"}


def positive_number(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def measurements(checks, raw):
    if (
        set(checks) != CHECKS
        or any(type(v) is not bool for v in checks.values())
        or set(raw) != set(SCALES)
    ):
        raise ValueError("Invalid placement checks or measurements")
    for k, v in raw.items():
        if k in ("wire", "crowded") and not checks["routable"] and v is None:
            continue
        if not positive_number(v):
            raise ValueError("Invalid placement metric")


def check_history(task, history, version, projected=None):
    source = "stm32" if projected is not None else PAIRS[task.id]
    audit = history["audit"]
    if not isinstance(audit, list) or not audit or history["source"] != source:
        raise ValueError("Invalid candidate audit")
    proposals = [e["seed"] for e in audit]
    if projected is None:
        seeds = validate_seeds(task, proposals, ALLOWED[version])
    else:
        seeds = projected
        if proposals != [s.model_dump(mode="json") for s in seeds]:
            raise ValueError("Unexpected cross-board candidate or provenance")
    seen = {}
    for i, (seed, entry) in enumerate(zip(seeds, audit, strict=True), 1):
        cid = f"H{i:02}"
        signature = identity(seed.plan)
        if entry["id"] != cid or entry.get("duplicate_of") != seen.get(signature):
            raise ValueError("Incorrect candidate identity")
        if signature not in seen:
            if "duplicate_of" in entry:
                raise ValueError("Unexpected duplicate marker")
            measurements(entry["checks"], entry["metrics"])
            seen[signature] = cid
    if Portfolio(task, audit).ranked() != history["ranked"]:
        raise ValueError("Invalid candidate ranking")
    return seeds


def check_row(row, task, audit):
    usage = row["usage"]
    for name in ("input_tokens", "output_tokens", "requests", "tool_calls"):
        if type(usage[name]) is not int or usage[name] < 0:
            raise ValueError("Invalid model usage")
    if not positive_number(usage["elapsed_seconds"]):
        raise ValueError("Invalid trial time")
    error = row["error"]
    if error is not None and (not isinstance(error, str) or not error.isidentifier()):
        raise ValueError("Invalid trial error")
    attempts = row["attempts"]
    if not isinstance(attempts, list) or len(attempts) > LIMIT or (not error and not attempts):
        raise ValueError("Invalid trial size")
    pool = pool_for(task, audit, row["mode"])
    adaptive = isinstance(pool, AdaptivePool)
    if not adaptive and "memory" in row:
        raise ValueError("Unexpected retrieval events")
    grades = []
    for n, a in enumerate(attempts, 1):
        maybe_retrieve(pool, row, n - 1)
        choice = Decision.model_validate(a["decision"])
        if adaptive:
            pool.check(choice)
        if choice.goal:
            choice.goal.check(task.refs)
        if choice.candidate_id and choice.candidate_id not in pool.plans:
            raise ValueError("Unavailable candidate")
        plan = Plan.model_validate(a["plan"])
        plan.check(task)
        signature = identity(plan)
        if signature in pool.used or (
            choice.method == "reuse" and signature != identity(pool.plans[choice.candidate_id])
        ):
            raise ValueError("Repeated or inconsistent placement")
        pool.used.add(signature)
        checks = a["checks"]
        measurements(checks, a["raw"])
        feasible = all(checks.values())
        score = evaluate(dict(raw=a["raw"]), task.profile, feasible, scales(task))["scores"][
            task.profile
        ]
        if score != a["score"] or (score >= TARGET and n != len(attempts)):
            raise ValueError("Invalid attempt score or extra attempt after pass")
        grades.append((feasible, score, all(checks[k] for k in LEGAL)))
        cid = None
        if feasible:
            cid = pool.record(plan, a["raw"], n)
        if a["candidate_id"] != cid:
            raise ValueError("Unexpected candidate ID")
        if adaptive:
            pool.observe(choice, score, cid)
    if adaptive:
        maybe_retrieve(pool, row, len(attempts))
        if row["memory"] != pool.evidence():
            raise ValueError("Inconsistent retrieval or recovery")
    winner = max(range(len(grades)), key=grades.__getitem__) if grades else None
    score = 0 if error else grades[winner][1]
    if (
        row["score"] != score
        or row["passed"] is not (score >= TARGET)
        or row["selected"] != (None if winner is None else winner + 1)
        or row["candidates"] != [item["id"] for item in pool.ranked()]
    ):
        raise ValueError("Invalid retained result")


def validate(data):
    try:
        plan = data["protocol"]
        held_out = plan["dataset"] == cross.DATASET
        adaptive = held_out or plan["dataset"] == ADAPTIVE
        suite = HOLDOUT if held_out else TRADE
        keys, repeats = plan["tasks"], plan["repeats"]
        version = plan["history_dataset"]
        if (
            not keys
            or not isinstance(keys, list)
            or len(set(keys)) != len(keys)
            or not set(keys) <= set(suite)
            or set(keys) != set(data["inputs"])
            or not isinstance(plan["model"], str)
            or not plan["model"]
            or (version != cross.DEVELOPMENT if held_out else version not in ALLOWED)
            or repeats not in (ADAPTIVE_REPEATS if adaptive else REPEATS)
            or type(repeats) is not int
            or plan != protocol(keys, repeats, version, plan["model"], adaptive)
        ):
            raise ValueError("Invalid study protocol")
        rows = data["trials"]
        if not isinstance(rows, list) or len(rows) != len(keys) * len(plan["modes"]) * repeats:
            raise ValueError("Incomplete study")
        seeds, prior = {}, {}
        cursor = iter(rows)
        for k in keys:
            h = data["inputs"][k]["history"]
            audit = h["audit"]
            projected = cross.check_inputs(suite[k], data["inputs"][k]) if held_out else None
            seeds[k] = check_history(suite[k], h, version, projected)
            prior[k] = []
            for repeat, pos, mode in schedule(k, repeats, adaptive):
                row = next(cursor)
                if (
                    type(row["repeat"]) is not int
                    or type(row["position"]) is not int
                    or (row["case"], row["repeat"], row["position"], row["mode"])
                    != (
                        k,
                        repeat,
                        pos,
                        mode,
                    )
                ):
                    raise ValueError("Missing, duplicate or out-of-order trial")
                check_row(row, suite[k], audit)
                prior[k].append(row)
        return seeds, prior
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed study evidence") from exc
