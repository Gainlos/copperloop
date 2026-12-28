"""Board-balanced policy selection from anonymous measurements on other boards."""

import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from .ablation import POLICIES
from .repair import failures, recover
from .search import BEAM

MODES = ("full", "latest", "no_access", "single")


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


def rank(training, x=None):
    """One nearest state per task. Average tasks within boards, then boards equally."""
    by_board = []
    for tasks in training.values():
        weights = []
        values = []
        for states in tasks:

            def distance(row):
                return sum(abs(a - b) for a, b in zip(x, row[0], strict=True))

            if x is None:
                pool = states
                weights.append(1)
            else:
                closest = min(map(distance, states))
                pool = [r for r in states if distance(r) == closest]
                weights.append(1 / (0.5 + closest) ** 2)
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


def decide(training, view, history):
    last = history[-1]
    x = features(view, last["score"], failures(view, last))
    values = rank(training, x)
    mode = max(values, key=values.get)
    initial = history[0]["score"] if len(history) > 1 else None
    return dict(
        policy=mode,
        features=x,
        utilities=values,
        widths=allocate(POLICIES[mode], x, last["score"], initial),
    )


def choose(training, view, goal, history):
    decision = decide(training, view, history)
    plan, trace = recover(
        view, goal, history, policy=POLICIES[decision["policy"]], widths=decision["widths"]
    )
    return plan, dict(**trace, selection=decision)


def submit_selected(problem, folder, request, history):
    plan, trace = choose(training_for(problem.task.board), problem.view, request, history)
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
