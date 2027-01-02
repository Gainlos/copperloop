"""Independent scalar Thevenin check and finite-domain conflict certificates."""

import math
from collections import Counter
from itertools import combinations, product

from ..docking.contract import pin
from ..transferlab.contract import need
from . import matrix, policy


def enumerate_stock():
    # Independent of combinations of edited positions in the proposer.
    def suffix(index, left):
        if index == len(policy.FITTED):
            yield ()
            return
        for value in sorted(policy.STOCK):
            cost = int(value != policy.FITTED[index])
            if cost <= left:
                for rest in suffix(index + 1, left - cost):
                    yield (value, *rest)

    return set(suffix(0, 2))


def divider(top, bottom):
    points = [
        (v * b / (t + b), 1000 * v / (t + b))
        for v in (1223, 1260)
        for t in (top * 0.99, top * 1.01)
        for b in (bottom * 0.99, bottom * 1.01)
    ]
    vs, loads = zip(*points, strict=True)
    return min(vs), max(vs), max(loads)


def scalar(settings, parts):
    pull, dump, lt, lb, ht, hb = parts
    lower, upper = divider(lt, lb), divider(ht, hb)
    cap = (1200 + settings["extra_nf"]) / 1000
    guards = settings["guard_mv"]
    rows = []
    for tolerances in product((99, 101), repeat=4):
        f, d, s, b = (
            v * x / 100 for v, x in zip((pull, dump, 10000, 10000), tolerances, strict=True)
        )
        load = d * (s + b) / (d + s + b)
        resistance = f * load / (f + load)
        ratio = b / (s + b)
        idle = 5250 * load / (load + f)
        final = max(0, 4750 * load / (load + f) - settings["leak_ua"] * resistance / 1000)
        held = idle / (resistance + 1)
        decay = math.exp(-settings["shed_us"] / (cap * resistance))
        charge = 1 - math.exp(-settings["recovery_us"] / (cap * resistance))
        rows.append(
            (
                500 - 5250 * decay - idle * (1 - decay),
                ratio * final * charge - lower[1] - guards,
                upper[0] - ratio * idle - guards,
                lower[0] - ratio * held - guards,
                ratio * 4750 - upper[1] - guards,
                settings["feed_ua"] - 5250000 / f,
                settings["bleed_ua"] - 5250000 / d,
                105 - max(lower[2], upper[2]),
            )
        )
    return [round(min(values), 6) for values in zip(*rows, strict=True)]


def conflict(violations):
    """All smallest sets of constraints excluding the entire edit space."""
    masks = set(violations)
    if 0 in masks:
        return []
    for count in range(1, len(policy.LIMITS) + 1):
        solutions = []
        for group in combinations(range(len(policy.LIMITS)), count):
            bits = sum(1 << i for i in group)
            if all(bits & mask for mask in masks):
                solutions.append([policy.LIMITS[i] for i in group])
        if solutions:
            return solutions
    raise ValueError("empty domain")


def task(settings, stock):
    vector = matrix.outcomes(settings, stock).tolist()
    rows = []
    masks = []
    good = []
    for design, fast in zip(stock, vector, strict=True):
        margins = scalar(settings, design)
        need(
            all(
                abs(a - b) <= 1.01e-6 and (a < 0) == (b < 0)
                for a, b in zip(margins, fast, strict=True)
            ),
            "numerical disagreement",
        )
        mask = sum(1 << i for i, h in enumerate(margins) if h < 0)
        masks.append(mask)
        edit = policy.changes(design)
        if not mask:
            good.append(edit)
        rows.append([edit, margins])
    minimum = min(map(len, good), default=None)
    return dict(
        settings=settings,
        initial=dict(zip(policy.LIMITS, rows[0][1], strict=True)),
        feasible=len(good),
        budget=minimum,
        solutions=[e for e in good if len(e) == minimum],
        conflicts=conflict(masks),
        coverage=pin(rows),
        violated={k: sum(bool(m & (1 << i)) for m in masks) for i, k in enumerate(policy.LIMITS)},
    )


def audit():
    stock = list(policy.options(2))
    need(
        len(stock) == len(set(stock)) == 778
        and enumerate_stock() == set(stock)
        and stock[0] == policy.FITTED,
        "domain",
    )
    return {name: task(policy.conditions(point), stock) for name, point in policy.SELECTED.items()}


def calibrate():
    stock = list(policy.options(2))
    log = []
    totals = Counter()
    distinct = set()
    for point in product(*policy.AXES):
        data = matrix.outcomes(policy.conditions(point), stock)
        valid = (data >= 0).all(axis=1).nonzero()[0].tolist()
        n = len(policy.changes(stock[valid[0]])) if valid else None
        selected = [i for i in valid if len(policy.changes(stock[i])) == n]
        totals[str(n) if n is not None else "review"] += 1
        distinct.add(tuple(selected))
        log.append([point, n, len(valid), selected])
    return dict(
        orders=len(log),
        designs=len(stock),
        distinct=len(distinct),
        counts=dict(totals),
        digest=pin(log),
    )


def grade(record, proposal):
    """A review must exhibit a smallest cover. A bill must be feasible and minimal."""
    need(type(proposal) is dict, "proposal")
    if set(proposal) == {"review"}:
        claim = proposal["review"]
        need(
            type(claim) is list
            and all(type(x) is str and x in policy.LIMITS for x in claim)
            and 1 <= len(set(claim)) == len(claim),
            "review",
        )
        valid = any(set(c) == set(claim) for c in record["conflicts"])
        return dict(ok=valid, reason="bounded_review" if valid else "unsupported_review")
    need(set(proposal) == {"parts"}, "proposal")
    parts = proposal["parts"]
    margins = scalar(record["settings"], policy.apply(parts))
    failures = [k for k, m in zip(policy.LIMITS, margins, strict=True) if m < 0]
    valid = not failures and len(parts) == record["budget"]
    return dict(
        ok=valid,
        reason="minimal" if valid else "failed_limits" if failures else "excess_changes",
        failures=failures,
        margins=dict(zip(policy.LIMITS, margins, strict=True)),
        parts=len(parts),
    )
