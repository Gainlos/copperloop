"""Independent ordinal-search client. No part numbers or analytical circuit equations."""

import math
from itertools import combinations, product


def space(counts, origin, bound):
    for cost in range(1, bound + 1):
        for ids in combinations(range(len(origin)), cost):
            for values in product(*([v for v in range(counts[i]) if v != origin[i]] for i in ids)):
                out = list(origin)
                for i, v in zip(ids, values, strict=True):
                    out[i] = v
                yield tuple(out)


def distance(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def changes(a, b):
    return sum(x != y for x, y in zip(a, b, strict=True))


def score(readings, scale):
    ratios = [max(0, -x) / s for x, s in zip(readings, scale, strict=True)]
    return (max(ratios), sum(ratios))


def adjacent(pool, observed, origin, scale):
    # Walk one ordinal step around the best measured point, widening on exhaustion.
    index = min(observed, key=lambda x: (score(observed[x], scale), changes(x, origin), x))
    return min(pool, key=lambda x: (distance(index, x), changes(x, origin), x))


def linear(pool, observed, origin, scale):
    # First sample each legal one-step direction. Then interpolate or extrapolate
    # from the closest two one-axis readings. Add effects across dimensions.
    baseline = observed[origin]
    moves = {}
    for x, y in observed.items():
        if changes(x, origin) == 1:
            i = next(i for i, v in enumerate(x) if v != origin[i])
            moves[i, x[i]] = y
    if len(observed) == 1 or any(distance(a, origin) == 1 for a in pool):
        return min(pool, key=lambda x: (distance(x, origin), x))
    estimates = {}

    def delta(i, t):
        if (i, t) in estimates:
            return estimates[i, t]
        samples = {z: q for (axis, z), q in moves.items() if i == axis}
        samples[origin[i]] = baseline
        a, b = sorted(samples, key=lambda k: (abs(t - k), k))[:2]
        f = (t - a) / (b - a)
        vec = [
            x + f * (y - x) - z for x, y, z in zip(samples[a], samples[b], baseline, strict=True)
        ]
        estimates[i, t] = vec
        return vec

    def rank(x):
        forecast = list(baseline)
        for i, v in enumerate(x):
            if v != origin[i]:
                forecast = [y + d for y, d in zip(forecast, delta(i, v), strict=True)]
        return (*score(forecast, scale), changes(x, origin), distance(x, origin), x)

    return min(pool, key=rank)


def shuffle(pool):
    # Stable Fisher-Yates order, no seed based on product or observations.
    state = 202701
    for i in range(len(pool) - 1, 0, -1):
        state = (1664525 * state + 1013904223) % 4294967296
        j = state * (i + 1) // 4294967296
        pool[i], pool[j] = pool[j], pool[i]


def act(ask, arm):
    job = ask("open_order", {})
    origin = tuple(job["start"])
    base = job["reserves"]
    seen = {origin: base}
    if min(base) >= 0:
        return ask("accept", dict(levels=list(origin)))
    if arm == "hold":
        return ask("defer", {})
    scale = [max(abs(x), 1e-12) for x in base]
    remaining = list(space(job["counts"], origin, job["limit"]))
    if arm == "sample":
        shuffle(remaining)
    best = None
    for _ in range(job["previews"]):
        if best is not None:
            remaining = [x for x in remaining if changes(x, origin) < changes(best, origin)]
        if not remaining:
            break
        if arm == "sample":
            target = remaining.pop()
        else:
            target = (adjacent if arm == "walk" else linear)(remaining, seen, origin, scale)
            remaining.remove(target)
        measured = ask("probe", dict(levels=list(target)))["reserves"]
        if any(not math.isfinite(v) for v in measured):
            raise ValueError("invalid observation")
        seen[target] = measured
        if min(measured) >= 0:
            best = target
            if changes(best, origin) == 1:
                break
    return ask("accept", dict(levels=list(best))) if best is not None else ask("defer", {})
