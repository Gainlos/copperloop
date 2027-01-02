"""Accumulate test costs across the exact blocks of eligible stock numbers."""

from functools import lru_cache
from itertools import product

import numpy as np

from ..blind.workorder import digest
from ..netsearch import inventory as inv
from ..transferlab.contract import need
from . import catalog

REVIEW = -1
FIELDS = ("choice", "calls", "attempted", "status", "edits")
LABELS = ("pass", "escape", "unresolved", "infeasible")
SECTIONS = ("all", "stock", "rewire", "impossible")


@lru_cache(maxsize=1)
def blocks():
    rows = {}
    contains = {
        i: np.asarray([j for j, v in enumerate(inv.OPTIONS) if i in v], dtype=np.int32)
        for i in range(8)
    }
    n = len(inv.OPTIONS)
    for design in product(*inv.f.DOMAINS):
        a, b, c = [
            contains[values.index(d)] for d, values in zip(design, inv.f.DOMAINS, strict=True)
        ]
        rows[design] = ((a[:, None, None] * n + b[None, :, None]) * n + c).ravel()
    return rows


def project(records, sequence, available, truth, budget=inv.BUDGET):
    # A circuit's rank relative to another circuit does not depend on inventory.
    # Visit all orders that can build this circuit and still have a budget.
    n = inv.SIZE
    selected = np.full(n, REVIEW, dtype=np.int16)
    cost = np.zeros(n, dtype=np.int16)
    attempted = cost.copy()
    mapping = blocks()
    pending = np.ones(n, dtype=bool)
    for k in sequence:
        length, passes, _ = records[k]
        where = mapping[catalog.CHOICES[k][1]]
        live = where[pending[where]]
        if not live.size:
            continue
        attempted[live] += 1
        spend = cost[live] + length
        cost[live] = np.minimum(spend, budget)
        if passes:
            selected[live[spend <= budget]] = k
            pending[live] = False
        else:
            pending[live[spend >= budget]] = False
    need(not np.any(pending), "short sequence")
    valid = np.asarray([min(truth[q]) >= 0 for q in catalog.CHOICES])
    edits = np.asarray([inv.edits(q[0]) for q in catalog.CHOICES])
    status = np.where(
        selected == REVIEW, np.where(available[:, -1] > 0, 2, 3), np.where(valid[selected], 0, 1)
    )
    terminal = np.where(selected == REVIEW, -1, edits[selected])
    return np.stack([selected, cost, attempted, status, terminal], axis=1).astype("<i2")


def metrics(data, available, truth):
    choice, cost, attempted, status, edits = data.T
    ok = status == 0
    best = np.argmax(available > 0, axis=1)
    need(np.all(available[ok, -1] > 0) and np.all(edits[ok] >= best[ok]), "solution")
    levels = np.asarray([min(truth[q][:7]) for q in catalog.CHOICES])
    feasible = levels[choice[ok]]
    return dict(
        count=len(data),
        outcomes={kind: int(np.sum(status == i)) for i, kind in enumerate(LABELS)},
        calls=int(cost.sum()),
        attempted=int(attempted.sum()),
        median_calls=float(np.median(cost)),
        distinct=len(np.unique(choice[ok])),
        changed=int(np.sum(ok & (edits > 0))),
        extra_orders=int(np.sum(edits[ok] > best[ok])),
        extra_terminals=int((edits[ok] - best[ok]).sum()),
        median_mv=round(float(np.median(feasible)), 6) if feasible.size else None,
        min_mv=float(feasible.min()) if feasible.size else None,
        digest=digest(data.astype("<i2").tobytes()),
    )


def groups(data, available, truth):
    filters = (
        np.ones(len(data), dtype=bool),
        available[:, 0] > 0,
        (available[:, 0] == 0) & (available[:, -1] > 0),
        available[:, -1] == 0,
    )
    return {
        key: metrics(data[mask], available[mask], truth)
        for key, mask in zip(SECTIONS, filters, strict=True)
    }


def paired(a, b):
    out = np.zeros((4, 4), dtype=np.int64)
    np.add.at(out, (a[:, 3], b[:, 3]), 1)
    return {f"{LABELS[x]}->{LABELS[y]}": int(out[x, y]) for x, y in np.argwhere(out > 0)}


def analyze(profiles, table):
    truth = inv.lookup(table)
    available = inv.feasible(table)
    data = {k: project(profiles[k], catalog.rank(), available, truth) for k in catalog.ARMS}
    totals = {k: groups(rows, available, truth) for k, rows in data.items()}
    return dict(groups=totals, paired=paired(*data.values())), data
