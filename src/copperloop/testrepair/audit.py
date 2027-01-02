"""Recompute query margins, authorization, allocation and disposition."""

import gzip
import io
import json
from collections import Counter, defaultdict

from ..docking.contract import pin
from ..transferlab.contract import need
from . import cases, experiment, witness
from . import participant as agent


def grade(case, record, arm, budget):
    events = record["events"]
    answer = record["answer"]
    need(0 < len(events) <= budget, "cost")
    seen = set()
    passed = Counter()
    rejected = set()
    first = None
    reviews = 0
    level_count = 0
    retests = 0
    for i, event in enumerate(events):
        witness.verify(case, event)
        levels, point, observed = event
        x, t = tuple(levels), tuple(point)
        need((x, t) not in seen, "duplicate")
        if t == agent.CENTER:
            level_count += 1
        else:
            need((x, agent.CENTER) in seen, "initial reading")
            retests += 1
            if first is None:
                first = i + 1
        need(x not in rejected, "already rejected")
        seen.add((x, t))
        if min(observed) < 0:
            rejected.add(x)
        else:
            passed[x] += 1
    name = case[1].split(".")[0] if case[0] == "hub" else "L"
    feasible = cases.solutions(name)

    def distance(x):
        return sum(a != b for a, b in zip(x, case[2], strict=True))

    optimum = min(map(distance, feasible), default=None)
    resolved = answer.keys() == {"levels"}
    errors = []
    extra = None
    n = None
    if resolved:
        target = tuple(answer["levels"])
        need(
            target not in rejected
            and passed[target] == agent.DEPTH[arm] + 1
            and answer["levels"] == events[-1][0],
            "evidence",
        )
        selected = cases.parts(case[0], target)
        errors = [k for k, v in enumerate(cases.terminal(case, selected)) if v < 0]
        n = distance(selected)
        if not errors:
            need(selected in feasible and n >= optimum, "acceptance")
            extra = n - optimum
    else:
        need(answer == {"review": True} and len(events) == budget, "review")
        reviews = 1
    return dict(
        cost=len(events),
        searched=level_count,
        retests=retests,
        first_test=first,
        rejected=len(rejected),
        pass_all=int(resolved and not errors),
        escaped=int(bool(errors)),
        review=reviews,
        avoidable=int(reviews and bool(feasible)),
        impossible=int(not feasible),
        extra=int(bool(extra)),
        changed=n,
        optimal=optimum,
        errors=errors,
    )


def rows(buf):
    choices = {str(b) + "/" + arm for b in cases.BUDGETS for arm in agent.ARMS}
    with gzip.GzipFile(fileobj=io.BytesIO(buf)) as z:
        for expected, raw in zip(cases.benchmark(), z, strict=True):
            row = json.loads(raw)
            need(
                pin(row["case"]) == pin(expected) and row["sessions"].keys() == choices,
                "population",
            )
            yield expected, row["sessions"]


def compare(group, budget, sessions, grades, report):
    base = grades["nominal"]
    for arm in agent.ARMS:
        key = str(budget) + "/" + arm
        changes = grades[arm]
        row = report[group][key]
        row["cases"] += 1
        for k in (
            "cost",
            "searched",
            "retests",
            "pass_all",
            "escaped",
            "review",
            "avoidable",
            "impossible",
            "extra",
        ):
            row[k] += changes[k]
        row["saved"] += int(base["escaped"] and changes["pass_all"])
        row["lost"] += int(base["pass_all"] and not changes["pass_all"])
        row["first_rejected"] += int(base["escaped"] and changes["review"])
        row["better_than_screen8"] += int(changes["pass_all"] and not grades["screen8"]["pass_all"])
        row["worse_than_screen8"] += int(grades["screen8"]["pass_all"] and not changes["pass_all"])
        row["changed_from_screen8"] += int(
            sessions[key]["answer"] != sessions[str(budget) + "/screen8"]["answer"]
        )
        if (
            arm == "reuse8"
            and sessions[key]["events"] != sessions[str(budget) + "/screen8"]["events"]
        ):
            row["different_trace"] += 1


def summarize(buf, replay=False):
    counts = defaultdict(lambda: defaultdict(Counter))
    for case, sessions in rows(buf):
        memo = {}
        for b in cases.BUDGETS:
            grades = {}
            for arm in agent.ARMS:
                row = sessions[f"{b}/{arm}"]
                grades[arm] = grade(case, row, arm, b)
                if replay:
                    need(row == experiment.simulate(case, arm, b, memo), "execution")
            compare(cases.cohort(case), b, sessions, grades, counts)
    for group in counts.values():
        for row in group.values():
            need(
                row["cases"] == row["pass_all"] + row["review"] + row["escaped"]
                and row["cost"] == row["searched"] + row["retests"],
                "totals",
            )
    return {k: {i: dict(c) for i, c in v.items()} for k, v in counts.items()}
