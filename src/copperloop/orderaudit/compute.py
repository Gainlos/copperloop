"""Exact order enumeration across signatures with per-case paired accounting."""

from collections import Counter

import numpy as np

from ..blind.workorder import digest
from ..transferlab.contract import need
from . import model as m


def signature(record):
    return (
        record["status"],
        len(record["steps"]),
        tuple(tuple(s["bad"]) for s in record["steps"] if s["bad"]),
    )


def costs(sig, permutations):
    status, n, failures = sig
    if status == "review":
        return np.full((2, len(permutations)), 127, dtype=np.int16)
    count = np.full((2, len(permutations)), n + 8, dtype=np.int16)
    rows = np.arange(len(permutations))
    recent = np.full(len(rows), -1, dtype=int)
    older = recent.copy()
    base = np.argsort(permutations, axis=1)
    for failing in failures:
        bad = np.array(failing)
        count[0] += np.min(base[:, bad], axis=1) + 1
        rank = np.where(older[:, None] == np.arange(8), -1, base)
        rank = np.where(recent[:, None] == np.arange(8), -2, rank)
        select = bad[np.argmin(rank[:, bad], axis=1)]
        count[1] += 1 + np.count_nonzero(rank < rank[rows, select][:, None], axis=1)
        older = np.where(select != recent, recent, older)
        recent = select
    need(np.all(count > 0), "cost")
    return count


def overview(data):
    return dict(
        mean=round(float(data.mean()), 6),
        median=float(np.median(data)),
        min=int(data.min()),
        max=int(data.max()),
        original=int(data[0]),
        histogram={
            str(int(v)): int(n) for v, n in zip(*np.unique(data, return_counts=True), strict=True)
        },
    )


def summarize(paths):
    perms = np.asarray(m.ORDERS, dtype=np.int8)
    groups = {}
    tensors = {}
    for cohort in ("hub", "lever", "diagnostic"):
        items = [p for p in paths if m.cases.cohort(p["case"]) == cohort]
        counts = Counter(map(signature, items))
        results = np.zeros((len(m.BUDGETS), len(perms), 8), dtype=np.int16)
        # Paired per-order quantities, never differences of marginal medians.
        for sig, repeats in counts.items():
            if sig[0] == "review":
                continue
            cost = costs(sig, perms)
            for idx, n in enumerate(m.BUDGETS):
                left, right = cost <= n
                base = 0 if sig[0] == "pass" else 4
                for j, x in enumerate((left, right, right & ~left, left & ~right)):
                    results[idx, :, j + base] += x.astype(np.int16) * repeats
        summary = {}
        for idx, n in enumerate(m.BUDGETS):
            a, b, g, h, c, d, i, j = results[idx].T
            need(np.array_equal(b - a, g - h) and np.array_equal(d - c, i - j), "pairing")
            summary[str(n)] = dict(
                before=overview(a),
                after=overview(b),
                delta=overview(b - a),
                improved=int(np.sum(b > a)),
                worse=int(np.sum(b < a)),
                tied=int(np.sum(a == b)),
                rescued=overview(g),
                lost=overview(h),
                errors_before=overview(c),
                errors_after=overview(d),
                new_errors=overview(i),
                removed_errors=overview(j),
                review_before=overview(len(items) - a - c),
                review_after=overview(len(items) - b - d),
            )
        tensors[cohort] = results
        groups[cohort] = dict(
            cases=len(items),
            patterns=len(counts),
            tables=digest(results.astype("<i2").tobytes()),
            results=summary,
        )
    return groups, tensors
