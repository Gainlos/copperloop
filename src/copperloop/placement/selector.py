"""Board-balanced policy selection from anonymous measurements on other boards."""

import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from .ablation import POLICIES
from .repair import diagnose, failures, recover
from .search import BEAM

MODES = ("full", "latest", "no_access", "single")
MIN_GAIN = 0.02  # one retry's utility cost
RADIUS = 0.5  # the distance scale used for weighting tasks


def features(view, score, faults):
    kinds = {f["kind"] for f in faults}
    return [
        int(view["trade"]["profile"] == "compact"),
        int(not faults),
        int("blocked" in kinds),
        int("length" in kinds),
        int("span" in kinds),
        round(score / 100, 4),
        min(len(view["moving"]) / 6, 1),
        min(len(view["links"]) / 8, 1),
    ]


def distance(x, y):
    return sum(abs(a - b) for a, b in zip(x, y, strict=True))


def rank(training, x=None):
    """One nearest state per task. Average tasks within boards, then boards equally."""
    by_board = []
    for tasks in training.values():
        weights = []
        values = []
        for states in tasks:
            if x is None:
                pool = states
                weights.append(1)
            else:
                closest = min(distance(x, r[0]) for r in states)
                pool = [r for r in states if distance(x, r[0]) == closest]
                weights.append(1 / (RADIUS + closest) ** 2)
            values.append([mean(r[1][j] for r in pool) for j in range(len(MODES))])
        by_board.append(
            [
                sum(w * v for w, v in zip(weights, col, strict=True)) / sum(weights)
                for col in zip(*values, strict=True)
            ]
        )
    return {
        m: round(mean(col), 6) for m, col in zip(MODES, zip(*by_board, strict=True), strict=True)
    }


def training_for(board, bank=None):
    if bank is None:
        bank = json.loads(Path(__file__).with_name("selector.json").read_bytes())
    training = {k: v for k, v in bank.items() if k != board}
    if len(training) != len(bank) - 1 or len(training) < 2:
        raise ValueError("Expected a known held-out board")
    return training


def allocate(policy, x, score, initial):
    """Allocate a single shared beam. Initial is None on the first retry."""
    # Give more space to a competitive guided search near the pass threshold.
    if not policy.restart:
        width = BEAM
    elif x[1] and score >= 69:
        width = 36
    elif initial is not None and score <= initial:
        width = 20
    elif x[2] or x[3]:
        width = 32
    else:
        width = 28
    return [width, BEAM - width] if policy.restart else [BEAM]


def assess(training, x, utilities):
    """Require a material gain over full and positive evidence on nearby boards.

    This is an evidence test, not an estimate of the probability of passing.
    A board has at most one vote regardless of the number of examples on it.
    """
    proposed = max(utilities, key=utilities.get)
    gain = round(utilities[proposed] - utilities["full"], 6)
    boards = {}
    for board, tasks in training.items():
        local = rank({board: tasks}, x)
        delta = round(local[proposed] - local["full"], 6)
        nearest = round(min(distance(x, y) for states in tasks for y, _ in states), 6)
        boards[board] = dict(distance=nearest, gain=delta, supports=nearest <= RADIUS and delta > 0)
    required = max(2, len(training) // 2 + 1)
    support = sum(b["supports"] for b in boards.values())
    reasons = []
    if proposed != "full":
        if gain < MIN_GAIN:
            reasons.append("small_gain")
        if support < required:
            reasons.append("weak_support")
    return dict(
        proposed=proposed,
        policy="full" if reasons else proposed,
        fallback=bool(reasons),
        confidence=dict(
            gain=gain,
            minimum=MIN_GAIN,
            support=support,
            required=required,
            radius=RADIUS,
            boards=boards,
            reasons=reasons,
        ),
    )


def decide(training, view, history, *, guard=False):
    last = history[-1]
    x = features(view, last["score"], failures(view, last))
    values = rank(training, x)
    mode = max(values, key=values.get)
    initial = history[0]["score"] if len(history) > 1 else None
    decision = assess(training, x, values) if guard else {"policy": mode}
    if decision.get("fallback"):
        # Restore the complete v0.6.2 policy, including its anchor-based allocation.
        widths = diagnose(view, history)["widths"]
    else:
        widths = allocate(POLICIES[mode], x, last["score"], initial)
    return dict(**decision, features=x, utilities=values, widths=widths)


def choose(training, view, goal, history, *, guard=False):
    decision = decide(training, view, history, guard=guard)
    plan, trace = recover(
        view, goal, history, policy=POLICIES[decision["policy"]], widths=decision["widths"]
    )
    return plan, dict(**trace, selection=decision)


def submit_selected(problem, folder, request, history, *, guard=False):
    plan, trace = choose(
        training_for(problem.task.board), problem.view, request, history, guard=guard
    )
    row = problem.submit(folder, plan)
    row.update(goal=request.model_dump(mode="json"), repair=trace, order=trace["order"])
    return row


def build_bank(archive, views):
    bank = defaultdict(list)
    for key, case in archive["cases"].items():
        board = archive["protocol"]["cases"][key]["board"]
        states = {}
        for s in case["states"]:
            m = case["measurements"][s["start"]]
            utilities = []
            for name in MODES:
                arm = s["arms"][name]
                utilities.append(
                    round(int(arm["passed"]) + arm["score"] / 500 - len(arm["attempts"]) * 0.02, 6)
                )
            states[s["start"]] = [features(views[key], m["score"], m["faults"]), utilities]
        bank[board].append(list(states.values()))
    return dict(bank)
