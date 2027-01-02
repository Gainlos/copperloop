"""Expand exact service histories and cross-check them with the unmodified client."""

from collections import Counter

import numpy as np

from ..docking.contract import pin
from ..netsearch import inventory as inv
from ..netsearch import trials
from ..transferlab.contract import need
from . import catalog, compute


def additional():
    seen = set(inv.selected())
    more = []
    for j in range(64):
        k = j * inv.SIZE // 64
        while k in seen:
            k += 1
        more.append(k)
        seen.add(k)
    return more


def exceptions(data):
    return {
        arm: {
            label: list(map(int, np.flatnonzero(rows[:, 3] == i)))
            for i, label in ((1, "escape"), (2, "unresolved"))
        }
        for arm, rows in data.items()
    }


def selection(index, sequence):
    allowed = inv.decode(index)
    for k in sequence:
        top, design = catalog.CHOICES[k]
        if all(d in domain for d, domain in zip(design, allowed, strict=True)):
            yield k


def expand(index, arm, row, profiles):
    selected, cost, tried, status, edits = map(int, row)
    events = []
    answer = dict(review=True)
    count = 0
    for key in selection(index, catalog.rank()):
        top, d = catalog.CHOICES[key]
        accepted, steps = catalog.probes((top, d), arm)
        need([len(steps), accepted, pin(steps)] == profiles[arm][key], "prefix")
        count += 1
        left = inv.BUDGET - len(events)
        events.extend(steps[:left])
        if accepted and len(steps) <= left:
            answer = dict(topology=list(top), design=list(d))
            need(key == selected and inv.edits(top) == edits and status in (0, 1), "submit")
            break
        if len(events) == inv.BUDGET:
            need(selected == compute.REVIEW and edits == -1 and status in (2, 3), "defer")
            break
    need(cost == len(events) and count == tried, "cost")
    return dict(answer=answer, events=events)


def confirm(profiles, data, table, prior):
    # The planned 320 orders plus all exceptional orders in this bounded population.
    cases = exceptions(data)
    extra = sorted({x for v in cases.values() for row in v.values() for x in row})
    selected = sorted(set([*inv.selected(), *additional(), *extra]))
    grades = inv.lookup(table)
    traces = {}
    witnesses = {}
    seen = Counter()
    for index in selected:
        feasible = inv.brute(index, grades)[-1] > 0
        for arm in catalog.ARMS:
            row = data[arm][index]
            projected = expand(index, arm, row, profiles)
            direct = trials.trial(index, arm)
            need(pin(projected) == pin({k: direct[k] for k in ("events", "answer")}), "program")
            if str(index) in prior:
                need(direct == prior[str(index)][arm], "v106")
            decision = direct["answer"]
            if "design" in decision:
                marks = grades[tuple(decision["topology"]), tuple(decision["design"])]
                verdict = 0 if min(marks) >= 0 else 1
                if verdict == 1:
                    seen[pin(decision)] += 1
            else:
                verdict = 2 if feasible else 3
            need(verdict == row[3], "status")
            label = f"{index}/{arm}"
            traces[label] = pin(direct)
            if verdict in (1, 2):
                witnesses[label] = direct
    return dict(
        count=len(traces),
        cases=cases,
        order_count=len(selected),
        trace_hash=pin(traces),
        replays=witnesses,
        escape_designs=dict(seen),
    )
