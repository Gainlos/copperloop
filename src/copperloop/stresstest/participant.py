"""Portable test selection. No product-specific values or grading oracle."""

from itertools import product
from random import Random

ARMS = ("sample", "orthogonal", "adaptive")
BUDGET = 16


def sample(width, seed=71670):
    return Random(seed).sample(list(product((-1, 1), repeat=width)), BUDGET)


def pairs(width):
    # Distinct nonzero binary contrasts produce four copies of each pair.
    return [
        tuple(1 if (i & j).bit_count() % 2 else -1 for j in range(1, width + 1)) for i in range(16)
    ]


def plan(arm, width, origin, probe):
    if width != 9 or arm not in ARMS:
        raise ValueError("unsupported experiment")
    tests = {}
    minima = list(origin)

    def read(x):
        if x in tests:
            raise ValueError("duplicate point")
        result = probe(x)
        tests[x] = result
        for i, v in enumerate(result):
            minima[i] = min(minima[i], v)

    if arm == "adaptive":
        for j in range(width):
            read(tuple(int(k == j) for k in range(width)))
        delta = [[v - r for v, r in zip(row, origin, strict=True)] for row in tests.values()]
        targets = []
        for i, r in enumerate(origin):
            changes = [row[i] for row in delta]
            drop = sum(map(abs, changes))
            if drop:
                x = tuple(-1 if d >= 0 else 1 for d in changes)
                targets.append((r / drop, i, x))
        while len(tests) < BUDGET:
            options = [
                (ratio, i, x) for ratio, i, x in targets if x not in tests and minima[i] >= 0
            ]
            if not options:
                break
            read(min(options)[2])
        for x in pairs(width):
            if len(tests) == BUDGET:
                break
            if x not in tests:
                read(x)
    else:
        for x in sample(width) if arm == "sample" else pairs(width):
            read(x)
    return [i for i, v in enumerate(minima) if v < 0]


def act(ask, arm):
    entry = ask("specification", {})

    def observe(x):
        return ask("measure", dict(point=list(x)))["margins"]

    flags = plan(arm, entry["width"], entry["nominal"], observe)
    return ask("conclude", dict(violations=flags))
