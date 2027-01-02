"""Finite probability calculations. Counts by edit distance are sufficient statistics."""

from collections import Counter
from fractions import Fraction
from functools import cache
from math import comb, sqrt

from ..transferlab.contract import need


def miss(n, k, t):
    need(0 <= k <= n and t >= 0, "domain")
    return Fraction(comb(n - k, min(t, n)), comb(n, min(t, n)))


def chances(counts, good, limit):
    """Uniform choice, dropping all strata at or above the cost of a success."""
    need(
        type(limit) is int
        and 0 <= limit <= 16
        and len(counts) == len(good)
        and all(
            type(n) is type(v) is int and 0 <= v <= n for n, v in zip(counts, good, strict=True)
        ),
        "populations",
    )
    if not any(good):
        return Fraction(0)
    first = next(i for i, n in enumerate(good) if n)
    invalid = tuple(n - g for n, g in zip(counts, good, strict=True))

    @cache
    def solve(t, remaining):
        d = len(remaining)
        if t == 0 or d <= first:
            return Fraction(0)
        total = sum(remaining) + sum(good[:d])
        if not any(good[first + 1 : d]):
            return 1 - miss(total, good[first], t)
        weighted = Fraction(good[first])
        for i, n in enumerate(remaining):
            if n:
                reduced = remaining[:i] + (n - 1,) + remaining[i + 1 :]
                weighted += n * solve(t - 1, reduced)
            if i > first and good[i]:
                weighted += good[i] * solve(t - 1, remaining[:i])
        return weighted / total

    value = solve(limit, invalid)
    solve.cache_clear()
    return value


def variance(n, masks, t):
    """Functional success variance under one order shared across all restarts."""
    need(masks and all(0 <= m < 1 << n for m in masks), "universe")
    counts = Counter(m.bit_count() for m in masks)
    unions = Counter((a | b).bit_count() for a in masks for b in masks)
    marginal = sum(num * miss(n, k, t) for k, num in counts.items())
    joint = sum(num * miss(n, k, t) for k, num in unions.items())
    return joint - marginal**2


def rational(n):
    return dict(
        numerator=str(n.numerator), denominator=str(n.denominator), value=round(float(n), 9)
    )


def estimate(groups, counts, cap):
    distribution = Counter(item["good"] for item in groups)
    table = []
    by_cost = []
    for hist, weight in sorted(distribution.items()):
        exact = chances(counts, hist, cap)
        total = 1 - miss(sum(counts), sum(hist), cap)
        need(
            0 <= exact <= total
            and chances(counts, hist, 1) == Fraction(next(n for n in hist if n), sum(counts)),
            "probability",
        )
        table.append(
            dict(hist=list(hist), count=weight, minimal=rational(exact), functional=rational(total))
        )
    for selected in [groups] + [[g for g in groups if g["min"] == n] for n in range(1, 4)]:
        h = Counter(g["good"] for g in selected)
        target = sum(q * chances(counts, hist, cap) for hist, q in h.items())
        any_hit = sum(q * (1 - miss(sum(counts), sum(hist), cap)) for hist, q in h.items())
        var = variance(sum(counts), [v["mask"] for v in selected], cap)
        need(var >= 0, "variance")
        by_cost.append(
            dict(
                failed_starts=len(selected),
                minimal=rational(target),
                functional=rational(any_hit),
                functional_variance=rational(var),
                functional_sd=round(sqrt(float(var)), 6),
            )
        )
    return dict(probabilities=table, by_cost=by_cost)
