"""Pair the program with exact feasibility, without revealing the grid at search time."""

from collections import Counter
from statistics import median

from ..docking.contract import pin
from ..transferlab.contract import need
from . import instrument, trials
from . import inventory as inv


def adjudicate(index, arm, answer, grades, supply):
    if answer == {"review": True}:
        return dict(status="unresolved" if supply[-1] else "infeasible")
    need(answer.keys() == {"design", "topology"}, "response")
    top, design = instrument.parse(inv.spec(index), answer)
    need(arm.startswith("free") or top == inv.FITTED, "policy")
    marks = grades[top, design]
    passed = min(marks) >= 0
    need(not passed or supply[inv.edits(top)] > 0, "availability")
    return dict(
        status="pass" if passed else "escape",
        edits=inv.edits(top),
        minimum=min(marks[:7]),
        failures=[k for k, v in zip(inv.f.LABELS, marks, strict=True) if v < 0],
        topology=list(top),
        design=list(design),
    )


def assess(index, arm, data, grades, supply, repeat):
    events = data["events"]
    need(0 < len(events) <= inv.BUDGET, "budget")
    if repeat:
        need(pin(trials.trial(index, arm)) == pin(data), "client")
    candidates = {}
    for top, d, point, marks in events:
        key = instrument.parse(inv.spec(index), dict(topology=top, design=d))
        need(arm.startswith("free") or key[0] == inv.FITTED, "access")
        need(len(point) == 9 and all(type(x) is int and x in (-1, 0, 1) for x in point), "axis")
        need(len(marks) == 10, "sample")
        group = candidates.setdefault(key, {})
        need(tuple(point) not in group and (group or tuple(point) == instrument.CENTER), "order")
        group[tuple(point)] = marks
    decision = adjudicate(index, arm, data["answer"], grades, supply)
    if "design" in decision:
        final = tuple(decision["topology"]), tuple(decision["design"])
        depth = 1 if arm == "first" else 9 if arm.endswith("8") else 13
        need(
            final in candidates
            and len(candidates[final]) == depth
            and all(min(v) >= 0 for v in candidates[final].values()),
            "evidence",
        )
    return dict(
        **decision,
        calls=len(events),
        tried=len(candidates),
        cohort=inv.group(supply),
        budget_exhausted="review" in data["answer"] and len(events) == inv.BUDGET,
    )


def summarize(results):
    valid = [r for r in results if r["status"] == "pass"]
    measured = [r["calls"] for r in results]
    return dict(
        count=len(results),
        outcomes=dict(Counter(r["status"] for r in results)),
        attempted=sum(r["tried"] for r in results),
        measurements=sum(measured),
        median_calls=median(measured),
        limit=sum(r["budget_exhausted"] for r in results),
        passes_by_edits=dict(Counter(str(r["edits"]) for r in valid)),
        distinct_designs=len({pin([r["topology"], r["design"]]) for r in valid}),
        distinct_networks=len({tuple(r["topology"]) for r in valid}),
        median_mv=median(r["minimum"] for r in valid) if valid else None,
        failures=dict(Counter(k for r in results for k in r.get("failures", []))),
    )


def contrast(study, left, right):
    transitions = Counter()
    per_group = Counter()
    losses = []
    for idx, data in study.items():
        a, b = data[left], data[right]
        transitions[a["status"] + "->" + b["status"]] += 1
        net = int(b["status"] == "pass") - int(a["status"] == "pass")
        if net < 0:
            losses.append(idx)
        per_group[a["cohort"]] += net
    return dict(transitions=dict(transitions), delta=dict(per_group), lost=sorted(losses))


def report(data, table, repeat=False):
    grades = inv.lookup(table)
    domain = inv.feasible(table)
    need(data.keys() == set(map(str, inv.selected())), "stockroom")
    study = {}
    for index in inv.selected():
        k = str(index)
        trials_here = data[k]
        need(trials_here.keys() == set(inv.ARMS), "arms")
        row = domain[index]
        need(inv.brute(index, grades) == row.tolist(), "stock census")
        study[k] = {a: assess(index, a, trials_here[a], grades, row, repeat) for a in inv.ARMS}
    totals = {}
    for arm in inv.ARMS:
        batch = [r[arm] for r in study.values()]
        totals[arm] = {
            k: summarize([r for r in batch if k == "all" or r["cohort"] == k])
            for k in ("all", "stock", "rewire", "impossible")
        }
    pairs = {
        a + "/" + b: contrast(study, a, b)
        for a, b in (
            ("first", "fixed8"),
            ("fixed8", "free8"),
            ("fixed12", "free12"),
            ("fixed8", "fixed12"),
            ("free8", "free12"),
        )
    }
    return dict(
        census=inv.census(domain),
        summary=totals,
        comparisons=pairs,
        per_order=pin(study),
        runtime_errors=0,
        run_count=len(study) * len(inv.ARMS),
    )


def explain(data, table, index, arm):
    need(index in inv.selected() and arm in inv.ARMS, "job")
    session = data[str(index)][arm]
    scores = inv.lookup(table)
    counts = inv.brute(index, scores)
    spec = inv.spec(index)
    result = assess(index, arm, session, scores, counts, True)
    return dict(
        stock=spec["stock"], cumulative_solutions=counts, arm=arm, result=result, session=session
    )
