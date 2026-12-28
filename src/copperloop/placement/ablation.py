"""Matched retries from measured failures. Search never receives other arms' results."""

from collections import Counter
from statistics import mean

from .controller import joint_feedback, trade_rule
from .dataset import LIMIT, Plan, TradeGoal
from .memory import identity
from .repair import FULL, Policy, failures, recover
from .search import solve_goal

POLICIES = {
    "full": FULL,
    "latest": Policy(backtrack=False),
    "no_access": Policy(access=False),
    "single": Policy(restart=False),
    "original": None,
}
SOURCES = ("start", "local", "model")


def requests(view, first):
    """Both requests depend only on the common failure and the public brief."""
    if first["passed"]:
        raise ValueError("Expected a failed starting measurement")
    prior = joint_feedback(view, first, LIMIT - 1)
    compact = view["trade"]["profile"] == "compact"
    return (
        trade_rule(view, prior),
        TradeGoal(
            scope="global",
            objective="minimax",
            compact=5 if compact else 0,
            separate=0 if compact else 5,
            spread=2,
            first=list(view["moving"])[::-1],
        ),
    )


def propose(view, request, history, policy):
    if policy is None:
        return solve_goal(view, request, history), None
    return recover(view, request, history, policy=policy)


def retained(indices, records):
    return max(
        indices,
        key=lambda i: (records[i]["trade"]["feasible"], records[i]["score"], records[i]["legal"]),
    )


def run_arm(view, start, goals, policy, measure, records):
    """Only the indices of this arm's submissions are visible to its next solver call."""
    indices = [start]
    steps = []
    reason = "budget"
    for goal in goals:
        history = [records[i] for i in indices]
        try:
            plan, trace = propose(view, goal, history, policy)
        except ValueError as exc:
            if not str(exc).startswith(
                ("No free joint placement", "No new placement", "No distinct placement")
            ):
                raise
            reason = "exhausted"
            break
        i = measure(plan)
        if i in indices:
            raise ValueError("Repeated layout within one policy")
        indices.append(i)
        steps.append(dict(index=i, repair=trace))
        if records[i]["passed"]:
            reason = "pass"
            break
    best = retained(indices, records)
    row = records[best]
    return dict(
        attempts=steps, selected=best, passed=row["passed"], score=row["score"], stop=reason
    )


def compact(view, row):
    return dict(
        plan=row["plan"],
        checks=row["checks"],
        raw=row["trade"]["raw"],
        score=row["score"],
        passed=row["passed"],
        faults=failures(view, row),
    )


def compare(view, seeds, submit):
    """Cache physical verification only after a policy has independently proposed a layout."""
    records = []
    cache = {}

    def measure(plan):
        key = identity(plan)
        if key not in cache:
            i = len(records)
            row = submit(i, plan)
            if identity(Plan.model_validate(row["plan"])) != key:
                raise ValueError("Verifier returned a different placement")
            records.append(row)
            cache[key] = i
        return cache[key]

    states = []
    for seed in seeds:
        start = measure(Plan.model_validate(seed["plan"]))
        row = records[start]
        current = compact(view, row)
        if any(seed[k] != current[k] for k in ("plan", "score", "raw", "checks")):
            raise ValueError("Failed state does not match archived measurement")
        goals = requests(view, row)
        arms = {
            name: run_arm(view, start, goals, policy, measure, records)
            for name, policy in POLICIES.items()
        }
        states.append(
            dict(
                source=seed["source"],
                origin=seed["origin"],
                start=start,
                requests=[g.model_dump(mode="json") for g in goals],
                arms=arms,
            )
        )
    return dict(measurements=[compact(view, r) for r in records], states=states)


def summarize(states):
    n = len(states)
    if not n:
        return {}
    full = [s["arms"]["full"] for s in states]
    out = {}
    for name in POLICIES:
        arms = [s["arms"][name] for s in states]
        traces = [a["repair"] for r in arms for a in r["attempts"] if a["repair"]]
        gains = sum(a["passed"] and not b["passed"] for a, b in zip(full, arms, strict=True))
        losses = sum(b["passed"] and not a["passed"] for a, b in zip(full, arms, strict=True))
        delta = mean(a["score"] - b["score"] for a, b in zip(full, arms, strict=True))
        out[name] = dict(
            n=n,
            passed=sum(a["passed"] for a in arms),
            first=sum(a["passed"] and len(a["attempts"]) == 1 for a in arms),
            mean=round(mean(a["score"] for a in arms), 4),
            retries=sum(len(a["attempts"]) for a in arms),
            exhausted=sum(a["stop"] == "exhausted" for a in arms),
            gains=gains,
            losses=losses,
            delta_pp=round(100 * (gains - losses) / n, 3),
            delta_score=round(delta, 4),
            backtracks=sum(t["backtrack"] for t in traces),
            restarts=sum(t["chosen"] == "restart" for t in traces),
            changed=sum(
                [v["index"] for v in a["attempts"]] != [v["index"] for v in b["attempts"]]
                for a, b in zip(full, arms, strict=True)
            ),
        )
    return out


def analyze(data):
    groups = {}
    count = Counter()
    for key, case in data["cases"].items():
        spec = data["protocol"]["cases"][key]
        count["measurements"] += len(case["measurements"])
        for state in case["states"]:
            count["states"] += 1
            count["retries"] += sum(len(a["attempts"]) for a in state["arms"].values())
            for axis in (spec["split"], spec["board"]):
                groups.setdefault(f"{axis}/{state['source']}", []).append(state)
    return dict(counts=dict(count), groups={k: summarize(v) for k, v in sorted(groups.items())})
