"""Summaries are over whole permutations, never confidence intervals over starting points."""

from math import ceil, sqrt
from statistics import fmean, pstdev

from ..transferlab.contract import need
from . import orders, theory


def distribution(values, base):
    sequence = sorted(values)
    count = len(values)
    return dict(
        count=count,
        mean=round(fmean(values), 6),
        sd=round(pstdev(values), 6),
        minimum=sequence[0],
        maximum=sequence[-1],
        lt=sum(x < base for x in values),
        le=sum(x <= base for x in values),
        q025=sequence[ceil(count * 0.025) - 1],
        median=sequence[ceil(count * 0.5) - 1],
        q975=sequence[ceil(count * 0.975) - 1],
    )


def aggregate(data, base):
    need(len(data) == orders.N, "trial count")
    need(
        all(
            len(row) == 2
            and len(row[0]) == len(row[1]) == 3
            and all(
                type(n) is type(m) is int and 0 <= m <= n <= limit
                for n, m, limit in zip(*row, (174, 251, 60), strict=True)
            )
            and row[0][2] == row[1][2]
            for row in data
        ),
        "inconsistent counts",
    )
    return [
        dict(
            overall=distribution([27 + sum(r[i]) for r in data], 27 + sum(base[i])),
            by_cost=[distribution([r[i][n] for r in data], base[i][n]) for n in range(3)],
        )
        for i in range(2)
    ]


def report(expected, rows, frozen):
    results = {k: aggregate(rows[k], frozen["counts"]) for k in orders.FAMILIES}
    failures = expected["by_cost"][0]
    functional = 27 + failures["functional"]["value"]
    minimal = 27 + failures["minimal"]["value"]
    rate = float(1 - theory.miss(sum(orders.COUNTS), 27, orders.BUDGET))
    return dict(
        frozen=frozen,
        mean_functional=round(functional, 6),
        mean_minimal=round(minimal, 6),
        shared_order_sd=failures["functional_sd"],
        independent_order_sd=round(sqrt(485 * rate * (1 - rate)), 6),
        series=results,
    )
