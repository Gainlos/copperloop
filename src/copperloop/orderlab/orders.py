"""Deterministic sensitivity measurements over complete shared permutations."""

import random
from collections import Counter

import numpy as np

from ..blind.workorder import digest
from ..blindprobe import participant
from ..crossmeter import study
from ..docking.contract import pin
from ..transferlab.contract import need

BUDGET = 16
SEED = 202701
N = 2048
FAMILIES = ("lcg", "python")
COUNTS = (21, 147, 343)
COSTS = tuple(c for c, n in enumerate(COUNTS, 1) for _ in range(n))


def population(source):
    feasible = {tuple(r["checked"]["selection"]["design"]) for r in source["native"].values()}
    winners = {i for i, x in enumerate(study.LEVELS) if study.design(x) in feasible}
    need(len(winners) == 27, "projects")
    ids = {t: i for i, t in enumerate(study.LEVELS)}
    cases = []
    for i, origin in enumerate(study.LEVELS):
        key = study.KEYS[i]
        if i in winners:
            frozen = source["grid"][key]["sample"]
            need(not frozen["points"] and frozen["decision"] == i, "original")
            continue
        options = [ids[x] for x in participant.space([8, 8, 8], origin, 3)]
        need(len(options) == len(set(options)) == 511 and i not in options, "positions")
        legal = [j for j, k in enumerate(options) if k in winners]
        dist = Counter(COSTS[j] for j in legal)
        cases.append(
            dict(
                key=key,
                min=min(dist),
                good=tuple(dist[c] for c in range(1, 4)),
                mask=sum(1 << j for j in legal),
                ranks=legal,
                options=options,
            )
        )
    return cases


def seed(family, i):
    need(family in FAMILIES and 0 <= i < N, "stream")
    return int(digest(f"CopperLoop-order-1/{family}/{i}".encode("ascii"))[:8], 16)


def ordering(family, initial):
    result = list(range(sum(COUNTS)))
    if family == "python":
        random.Random(initial).shuffle(result)
    elif family == "lcg":
        state = initial
        for i in range(510, 0, -1):
            state = (1664525 * state + 1013904223) % (2**32)
            j = state * (i + 1) // (2**32)
            result[i], result[j] = result[j], result[i]
    else:
        raise ValueError("generator")
    return result[::-1]


def replay(ranks, order, cap=BUDGET):
    """Scalar deletion-based trace with only weighted Hamming cost as a filter."""
    ok = set(ranks)
    tested = []
    best = None
    for pos in order:
        if len(tested) == cap:
            break
        if best is not None and COSTS[pos] >= COSTS[best]:
            continue
        tested.append(pos)
        if pos in ok:
            best = pos
            if COSTS[best] == 1:
                break
    return tested, best


def original(groups, grid):
    rank = ordering("lcg", SEED)
    actual = list(range(511))
    participant.shuffle(actual)
    need(rank == actual[::-1], "order")
    table = [[0] * 3 for _ in range(2)]
    for group in groups:
        expected = grid[group["key"]]["sample"]
        steps, best = replay(group["ranks"], rank)
        options = group["options"]
        need(
            [options[i] for i in steps] == expected["points"]
            and (options[best] if best is not None else None) == expected["decision"],
            "sequence",
        )
        if best is not None:
            col = group["min"] - 1
            table[0][col] += 1
            table[1][col] += int(COSTS[best] == col + 1)
    return dict(counts=table, first=rank[:BUDGET], order=pin(rank))


def sweep(groups, orders, cap=BUDGET):
    """Compile jump tables to the next affordable position, for many orders in parallel."""
    good = np.zeros((len(groups), 512), dtype=bool)
    for i, row in enumerate(groups):
        good[i, row["ranks"]] = True
    minimum = np.asarray([v["min"] for v in groups], dtype=np.int16)
    count = len(orders)
    ranks = np.full((count, 512), 511, dtype=np.int16)
    ranks[:, :511] = orders
    costs = np.array([*COSTS, 4], dtype=np.int16)[ranks]
    jumps = np.full((count, 5, 512), 511, dtype=np.int16)
    for k in (2, 3, 4):
        allowed = np.where(costs < k, np.arange(512), 511)
        jumps[:, k] = np.minimum.accumulate(allowed[:, ::-1], axis=1)[:, ::-1]
    at = np.zeros((count, len(groups)), dtype=np.int16)
    best = np.full_like(at, 4)
    x = np.arange(count)[:, None]
    y = np.arange(len(groups))[None, :]
    for _ in range(cap):
        target = jumps[x, best, at]
        hit = good[y, ranks[x, target]]
        best = np.where(hit, costs[x, target], best)
        at = np.minimum(511, target + 1)
    return [
        [[int(n) for n in row[:3]], [int(n) for n in row[3:]]]
        for row in np.column_stack(
            [
                np.count_nonzero(condition[:, minimum == k], axis=1)
                for condition in (best < 4, best == minimum)
                for k in range(1, 4)
            ]
        )
    ]


def simulate(groups, family, count=N):
    seeds = [seed(family, i) for i in range(count)]
    need(len(set(seeds)) == count and SEED not in seeds, "distinct seeds")
    rows = []
    for start in range(0, count, 64):
        permutations = [ordering(family, s) for s in seeds[start : start + 64]]
        data = sweep(groups, permutations)
        for i in (0, len(permutations) - 1):
            check = [[0] * 3 for k in range(2)]
            for g in groups:
                _, best = replay(g["ranks"], permutations[i])
                if best is not None:
                    check[0][g["min"] - 1] += 1
                    check[1][g["min"] - 1] += int(COSTS[best] == g["min"])
            need(data[i] == check, "independent replay")
        rows.extend(data)
    return rows
