"""Direct replay against the earlier client in a private module namespace."""

import hashlib
from types import FunctionType, SimpleNamespace

from ..docking.contract import pin
from ..testrepair import experiment
from ..transferlab.contract import need
from . import model as m


def with_globals(f, **changes):
    return FunctionType(
        f.__code__, {**f.__globals__, **changes}, f.__name__, f.__defaults__, f.__closure__
    )


def variant(order):
    pts = m.agent.tests.pairs(9)
    rotated = [pts[i] for i in order] + pts[8:]
    client = with_globals(m.agent.execute, tests=SimpleNamespace(pairs=lambda width: list(rotated)))
    return with_globals(experiment.simulate, agent=SimpleNamespace(execute=client))


def verify(paths, tensors):
    all_runs = {}
    for record in paths:
        case = record["case"]
        memo = {}
        group = m.cases.cohort(case)
        for j in m.CHECKS:
            run = variant(m.ORDERS[j])
            for idx, b in enumerate(m.BUDGETS):
                statuses = []
                for i, arm in enumerate(m.ARMS):
                    observed = run(case, arm, b, memo)
                    expected, answer = m.project(record, m.ORDERS[j], i == 1, b)
                    need(
                        [(x, tuple(p)) for x, p, _ in observed["events"]] == expected
                        and observed["answer"] == answer,
                        "replay",
                    )
                    status = "review"
                    if "levels" in answer:
                        design = m.cases.parts(case[0], answer["levels"])
                        status = "pass" if min(m.cases.terminal(case, design)) >= 0 else "escape"
                        need(status == record["status"], "verdict")
                    statuses.append(status)
                    slot = all_runs.setdefault((group, j, idx), [hashlib.sha256(), [0] * 8])
                    slot[0].update(m.cases.study.line([case[1], arm, observed]))
                for offset, kind in ((0, "pass"), (4, "escape")):
                    x, y = [v == kind for v in statuses]
                    for r, value in enumerate((x, y, y and not x, x and not y)):
                        slot[1][r + offset] += int(value)
    result = {}
    for (group, index, idx), (code, counts) in all_runs.items():
        need(tensors[group][idx, index].tolist() == counts, "enumeration")
        result[f"{group}/{index}/{m.BUDGETS[idx]}"] = code.hexdigest()
    return dict(
        digests=result,
        count=len(paths) * len(m.BUDGETS) * len(m.CHECKS) * 2,
        protocol=pin(m.CHECKS),
    )
