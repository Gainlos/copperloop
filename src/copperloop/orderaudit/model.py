"""Trace the nominal candidate path up to the longest useful prefix."""

from functools import lru_cache
from itertools import permutations

from ..docking.contract import pin
from ..testrepair import cases, witness
from ..testrepair import participant as agent
from ..transferlab.contract import need

ARMS = ("screen8", "reuse8")
BUDGETS = (26, 27, 28, 29, 30)
ORDERS = tuple(permutations(range(8)))
CHECKS = (0, 1, 5040, 7128, 10080, 20159, 26891, 36037, 40319)
POINTS = tuple(agent.tests.pairs(9)[:8])


@lru_cache(maxsize=12000)
def read(family, key, design):
    if family == "lever":
        return tuple(witness.lever(design, x) for x in (agent.CENTER, *POINTS))
    policy = cases.hub
    settings = policy.conditions(policy.SELECTED[key])
    return tuple(witness.hub(settings, design, x) for x in (agent.CENTER, *POINTS))


def path(case):
    order = cases.statement(case, max(BUDGETS))
    family, key, _ = case
    origin = tuple(order["fitted"])
    choice = tuple(order["start"])
    options = list(agent.ordinal.space(order["counts"], origin, order["edits"]))
    visited = {}
    steps = []
    tests = 0
    status = "review"
    while len(visited) + tests < max(BUDGETS):
        design = cases.parts(family, choice)
        data = read(family, "L" if family == "lever" else key.split(".")[0], design)
        nominal = [round(x, 6) for x in data[0]]
        visited[choice] = nominal
        bad = None
        if min(nominal) >= 0:
            bad = [i for i, v in enumerate(data[1:]) if min(round(x, 6) for x in v) < 0]
            if not bad:
                status = "pass" if min(cases.terminal(case, design)) >= 0 else "escape"
            else:
                tests += 1
        steps.append(
            dict(
                choice=list(choice),
                bad=bad,
                readings=pin([[round(x, 6) for x in row] for row in data]),
            )
        )
        if status != "review":
            break
        if choice in options:
            options.remove(choice)
        if origin not in visited:
            choice = origin
        else:
            scale = [max(abs(v), 1e-12) for v in visited[origin]]
            choice = agent.ordinal.linear(options, visited, origin, scale)
    return dict(case=case, steps=steps, status=status)


def project(record, order, reuse, budget):
    events = []
    history = []
    for row in record["steps"]:
        levels = row["choice"]
        if len(events) == budget:
            break
        events.append((levels, agent.CENTER))
        bad = row["bad"]
        if bad is None:
            continue
        priority = tuple(dict.fromkeys([*history, *order])) if reuse else order
        for i in priority:
            if len(events) == budget:
                return events, {"review": True}
            events.append((levels, POINTS[i]))
            if i in bad:
                history = [i, *[j for j in history if j != i]][:2]
                break
        else:
            return events, {"levels": levels}
    need(len(events) == budget, "missing path")
    return events, {"review": True}
