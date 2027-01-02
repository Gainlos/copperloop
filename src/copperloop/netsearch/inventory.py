"""Index stock restrictions independently of the observed design quality."""

import hashlib
from collections import Counter
from functools import lru_cache
from itertools import combinations, product

import numpy as np

from ..docking.contract import pin
from ..netwindow import nodes
from ..transferlab.contract import need

f = nodes.f
OPTIONS = tuple(combinations(range(8), 3))
SIZE = len(OPTIONS) ** 3
BUDGET = 28
COUNT = 256
FITTED = nodes.TOPOLOGIES[0]
ARMS = ("first", "fixed8", "free8", "fixed12", "free12")


@lru_cache(maxsize=1)
def selected():
    def key(i):
        return hashlib.sha256(f"copperloop-window-v106/{i}".encode("ascii")).digest()

    return tuple(sorted(range(SIZE), key=key)[:COUNT])


def decode(index):
    need(type(index) is int and 0 <= index < SIZE, "stock")
    left, c = divmod(index, len(OPTIONS))
    a, b = divmod(left, len(OPTIONS))
    return [[values[k] for k in OPTIONS[j]] for j, values in zip((a, b, c), f.DOMAINS, strict=True)]


def spec(index):
    return dict(
        stock=decode(index),
        fitted=list(FITTED),
        ports=list(map(list, nodes.PORTS)),
        fixed=[11500, 11500, 6040, 6040],
        supply=12,
        logic=5,
        limits=dict(guard_mv=15, contact_ma=5, common_drop=2, power_mw=100),
        contacts=[list(x) for x in f.CONTACTS],
        budget=BUDGET,
    )


def edits(top):
    return sum(a != b for a, b in zip(FITTED, top, strict=True))


def lookup(table):
    return {(tuple(x["top"]), tuple(d)): v for x in table["networks"] for d, v, _ in x["choices"]}


def feasible(table):
    # For each design mark the Cartesian block of stock triples that can build it.
    by_stock = np.zeros((len(OPTIONS),) * 3 + (4,), dtype=np.int16)
    contains = {i: np.asarray([j for j, v in enumerate(OPTIONS) if i in v]) for i in range(8)}
    for (top, d), marks in lookup(table).items():
        if min(marks) < 0:
            continue
        chosen = [contains[domain.index(v)] for domain, v in zip(f.DOMAINS, d, strict=True)]
        by_stock[np.ix_(*chosen, [edits(top)])] += 1
    return by_stock.reshape(SIZE, 4).cumsum(axis=1)


def group(row):
    return "stock" if row[0] else "rewire" if row[-1] else "impossible"


def summarize(rows):
    return dict(
        total=len(rows),
        groups=dict(Counter(map(group, rows))),
        feasible_at_most=np.count_nonzero(rows, axis=0).tolist(),
        solutions_per_order={str(k): v for k, v in sorted(Counter(map(int, rows[:, -1])).items())},
        counts_hash=pin(rows.tolist()),
    )


def census(rows):
    return {
        key: summarize(samples)
        for key, samples in (
            ("all", rows),
            ("sample", rows[list(selected())]),
            ("mcp", rows[list(selected()[:8])]),
        )
    }


def brute(index, grades):
    parts = decode(index)
    tally = [0] * 4
    for top, design in product(nodes.TOPOLOGIES, product(*parts)):
        if min(grades[top, design]) >= 0:
            for k in range(edits(top), 4):
                tally[k] += 1
    return tally
