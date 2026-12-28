"""Recompute decisions, measurement grades, retained scores and paired comparisons offline."""

from collections import Counter
from statistics import mean

from copperloop.placement import selector
from copperloop.placement.dataset import LIMIT, Plan
from copperloop.placement.memory import identity
from copperloop.placement.repair import NEAR
from copperloop.placement.search import BEAM
from copperloop.placement.study_verify import LEGAL, measurements
from copperloop.placement.trade import TARGET, evaluate

COMPARISONS = ("adaptive", "static", "full", "single", "original")


def quality(r):
    return all(r["checks"].values()), r["score"], all(r["checks"][k] for k in LEGAL)


def anchor_quality(r):
    faults = r["faults"]
    return (*quality(r), -sum(f["kind"] == "blocked" for f in faults), -len(faults))


def check_measurement(view, a, seen):
    plan = Plan.model_validate(a["plan"])
    key = identity(plan)
    if key in seen or sorted(p.ref for p in plan.placements) != sorted(view["moving"]):
        raise ValueError("Repeated pose or unexpected moving set")
    seen.add(key)
    measurements(a["checks"], a["raw"])
    trade = view["trade"]
    feasible = all(a["checks"].values())
    score = evaluate(dict(raw=a["raw"]), trade["profile"], feasible, trade["zero_full"])["scores"][
        trade["profile"]
    ]
    if (
        score != a["score"]
        or a["passed"] is not (score >= TARGET)
        or not isinstance(a["faults"], list)
        or bool(a["faults"]) == feasible
    ):
        raise ValueError("Invalid measurement or grade")


def check_decision(training, view, h, a, control):
    previous = h[-1]
    features = selector.features(view, previous["score"], previous["faults"])
    utilities = selector.rank(training, features)
    mode = "full" if control == "budget_only" else max(utilities, key=utilities.get)
    fallback = False
    if control in ("guard", "small_gain", "weak_support"):
        decision = selector.assess(training, features, utilities)
        if control != "guard":
            blocked = control in decision["confidence"]["reasons"]
            decision["confidence"]["reasons"] = [control] if blocked else []
            decision.update(fallback=blocked, policy="full" if blocked else mode)
        if (
            any(a[k] != value for k, value in decision.items())
            or a["fallback"] is not decision["fallback"]
        ):
            raise ValueError("Incorrect confidence or fallback")
        mode = decision["policy"]
        fallback = decision["fallback"]
    policy = selector.POLICIES[mode]
    best = (
        max(range(len(h)), key=lambda i: anchor_quality(h[i])) if policy.backtrack else len(h) - 1
    )
    near = all(h[best]["checks"].values()) and h[best]["score"] >= TARGET - NEAR
    widths = selector.allocate(
        policy, features, previous["score"], h[0]["score"] if len(h) > 1 else None
    )
    if (fallback or control == "policy_only") and policy.restart:
        w = (32 if near else 28) if len(h) == 1 else (20 if near else 16)
        widths = [w, BEAM - w]
    allowed = {"local" if near else "access"}
    if policy.restart:
        allowed.add("restart")
    if (
        a["features"] != features
        or a["utilities"] != utilities
        or a["policy"] != mode
        or a["widths"] != widths
        or a["anchor"] != best + 1
        or a["chosen"] not in allowed
    ):
        raise ValueError("Incorrect selection, anchor or search budget")


def verify(rows, archive, tasks, bank, control=None, *, adaptive_scores=None):
    expected = [
        (k, i)
        for k, case in archive["cases"].items()
        for i, s in enumerate(case["states"])
        if not control or s["source"] == "start"
    ]
    for r, (key, index) in zip(rows, expected, strict=True):
        case = archive["cases"][key]
        state = case["states"][index]
        board = tasks[key]["board"]
        view = tasks[key]["observation"]
        training = selector.training_for(board, bank)
        values = selector.rank(training)
        fixed = max(values, key=values.get)
        first = case["measurements"][state["start"]]
        if (
            r["case"] != key
            or r["board"] != board
            or r["index"] != index
            or r["static"] != fixed
            or r["source"] != state["source"]
            or r["initial"] != first["score"]
        ):
            raise ValueError("Wrong fold, state or training baseline")
        history = [first]
        seen = {identity(Plan.model_validate(first["plan"]))}
        for a in r["attempts"]:
            if len(history) >= LIMIT or history[-1]["passed"]:
                raise ValueError("Retry past pass or budget")
            check_decision(
                training,
                view,
                history,
                a,
                control or ("guard" if adaptive_scores is not None else None),
            )
            check_measurement(view, a, seen)
            history.append(a)
        winner = max(range(len(history)), key=lambda i: quality(history[i]))
        scores = {m: state["arms"][m]["score"] for m in ("full", "original", "single")}
        scores.update(static=state["arms"][fixed]["score"], adaptive=history[winner]["score"])
        if adaptive_scores is not None:
            scores["guarded"] = scores["adaptive"]
            scores["adaptive"] = adaptive_scores[key, index]
        if (
            r["scores"] != scores
            or r["selected"] != winner
            or r["exhausted"] is not (len(history) < LIMIT and not history[-1]["passed"])
        ):
            raise ValueError("Inconsistent retained result")


def summarize(rows):
    result = {}
    for mode in COMPARISONS:
        scores = [r["scores"][mode] for r in rows]
        pairs = [(r["scores"]["adaptive"], r["scores"][mode]) for r in rows]
        by_board = [
            mean(r["scores"][mode] >= TARGET for r in rows if r["board"] == board)
            for board in sorted({r["board"] for r in rows})
        ]
        result[mode] = dict(
            passed=sum(s >= TARGET for s in scores),
            mean=round(mean(scores), 4),
            board_macro_pct=round(100 * mean(by_board), 3),
            gains=sum(a >= TARGET > b for a, b in pairs),
            losses=sum(b >= TARGET > a for a, b in pairs),
            delta=round(mean(a - b for a, b in pairs), 4),
        )
    steps = [a for r in rows for a in r["attempts"]]
    return dict(
        n=len(rows),
        modes=result,
        retries=len(steps),
        policies=dict(Counter(a["policy"] for a in steps)),
        widths=dict(Counter("/".join(map(str, a["widths"])) for a in steps)),
        switches=sum(len({a["policy"] for a in r["attempts"]}) > 1 for r in rows),
    )


def analyze(data, controls, archive, tasks, bank):
    rows = data["rows"]
    try:
        verify(rows, archive, tasks, bank)
        if set(controls) != {"budget_only", "policy_only"}:
            raise ValueError("Missing controls")
        for key, group in controls.items():
            verify(group, archive, tasks, bank, key)
    except (KeyError, IndexError, TypeError, ArithmeticError, AttributeError) as exc:
        raise ValueError("Malformed study archive") from exc
    groups = {}
    for source in ("start", "local", "model"):
        subset = [r for r in rows if r["source"] == source]
        groups[source] = summarize(subset)
        for b in bank:
            part = [r for r in subset if r["board"] == b]
            if part:
                groups[f"{b}/{source}"] = summarize(part)
    return dict(groups=groups, exploratory={k: summarize(g) for k, g in controls.items()})
