"""Price each soft target against independent static deliverability."""

from pathlib import Path

import numpy as np

from ..blind.workorder import digest
from ..docking.contract import pin
from ..netsearch import instrument
from ..netsearch import inventory as inv
from ..stockaudit import catalog, compute, replay
from ..transferlab.contract import need
from . import planner as p

CHECKS = tuple(
    sorted(set(inv.selected()[:32]) | set(replay.additional()[:8]) | {629, 296, 15965, 34794})
)


def policy(folder):
    return dict(
        plan=digest((folder / "PLAN.md").read_bytes()),
        program=digest(Path(p.__file__).read_bytes()),
        driver=digest(Path(__file__).read_bytes()),
        modes=list(p.MODES),
        targets=list(p.TARGETS),
        checks=list(CHECKS),
        budget=inv.BUDGET,
    )


def context(grades, prices):
    vol = np.array([min(grades[q][:7]) for q in catalog.CHOICES])
    mm = np.array([round(prices[q[0]][0] * 1e6) for q in catalog.CHOICES], dtype=np.int64)
    best = np.full(inv.SIZE, -np.inf)
    for j, q in enumerate(catalog.CHOICES):
        if min(grades[q]) < 0:
            continue
        ids = compute.blocks()[q[1]]
        best[ids] = np.maximum(best[ids], vol[j])
    return vol, mm, best


def trial(index, mode, mv, prices):
    spec = inv.spec(index)
    events = []

    def meter(top, d, point):
        values = instrument.measure(top, d, point)
        events.append([top, d, point, values])
        return values

    decision = p.execute(spec, mv, mode, prices, meter)
    return dict(answer=decision, events=events)


def study(table, prices, profiles, previous):
    grades = inv.lookup(table)
    stock = inv.feasible(table)
    voltage, mm, best = context(grades, prices)
    model = p.client.model_of(catalog.FILL)
    output = {}
    for mode in p.MODES:
        predicted = np.array([p.prediction(model, *q, mode) for q in catalog.CHOICES])
        variants = {}
        for target in p.TARGETS:
            sequence = [catalog.BY_CHOICE[q] for q in p.choices(catalog.FILL, target, mode, prices)]
            data = compute.project(profiles, sequence, stock, grades)
            stats = compute.metrics(data, stock, grades)
            if mode == "linear" and target in (0, 50):
                other = previous["stats"]["length" if not target else "headroom"]["summary"]
                need(stats == other, "reference")
            passed = data[:, 3] == 0
            keys = data[:, 0]
            chosen = keys[passed]
            hit = passed & (voltage[keys] >= target)
            missed = np.flatnonzero((best >= target) & ~hit)
            need(not np.any(hit & (best < target)), "counterfactual")
            variants[str(target)] = dict(
                eligible=int((best >= target).sum()),
                attained=int(hit.sum()),
                missed=len(missed),
                first=list(map(int, missed[:4])),
                predicted_only=int(np.sum(passed & (predicted[keys] >= target) & ~hit)),
                mean_mm=round(float(mm[chosen].mean() / 1e6), 6),
                delivered=stats["outcomes"],
                median_mv=stats["median_mv"],
                calls=stats["calls"],
                fingerprint=stats["digest"],
            )
        output[mode] = dict(
            targets=variants,
            estimates=10 if mode == "linear" else 18,
            under=int((predicted < voltage - 0.000001).sum()),
            over=int((predicted > voltage + 0.000001).sum()),
            worst_error=round(float(abs(predicted - voltage).max()), 6),
        )
    return output


def verify(table, prices, profiles):
    grades = inv.lookup(table)
    stock = inv.feasible(table)
    traces = {}
    for mode in p.MODES:
        for target in p.TARGETS:
            sequence = [catalog.BY_CHOICE[q] for q in p.choices(catalog.FILL, target, mode, prices)]
            data = compute.project(profiles, sequence, stock, grades)
            for index in CHECKS:
                measured = trial(index, mode, target, prices)
                decision = measured["answer"]
                chosen, used, tried, status, edits = map(int, data[index])
                actual = measured["events"]
                need(
                    len(actual) == used and len({(top, d) for top, d, _, _ in actual}) == tried,
                    "cost",
                )
                if chosen >= 0:
                    top, d = catalog.CHOICES[chosen]
                    need(
                        decision == dict(topology=list(top), design=list(d))
                        and inv.edits(top) == edits
                        and status == int(min(grades[top, d]) < 0),
                        "selection",
                    )
                else:
                    need(decision == dict(review=True) and status in (2, 3), "review")
                traces[f"{mode}/{target}/{index}"] = pin(measured)
    return dict(sessions=len(traces), trace=pin(traces))
