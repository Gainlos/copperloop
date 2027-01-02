from fractions import Fraction
from itertools import permutations
from math import factorial
from pathlib import Path

import pytest

from copperloop.orderlab import orders, runner, theory

FOLDER = Path("docs/evaluation/v91")


@pytest.mark.parametrize("winners", [(0,), (0, 4, 6), (3, 4, 6), (6,), (0, 1, 2, 3, 4, 5, 6), ()])
def test_exhaustive_deletion(winners):
    costs = [1, 1, 1, 2, 2, 2, 3]
    ideal = min((costs[i] for i in winners), default=0)
    successes = [0] * 8
    for order in permutations(range(7)):
        best = 4
        calls = 0
        for c in order:
            if costs[c] >= best:
                continue
            calls += 1
            if c in winners:
                best = costs[c]
                if best == ideal:
                    for n in range(calls, 8):
                        successes[n] += 1
                    break
    good = tuple(sum(costs[i] == level for i in winners) for level in (1, 2, 3))
    for budget in range(8):
        assert theory.chances((3, 3, 1), good, budget) == Fraction(successes[budget], factorial(7))


def test_shared_covariance():
    masks = [0b10011, 0b00110, 0b00001, 0b00001]
    samples = []
    for row in permutations(range(5)):
        seen = sum(1 << k for k in row[:2])
        samples.append(sum(bool(seen & v) for v in masks))
    mean = Fraction(sum(samples), len(samples))
    assert theory.variance(5, masks, 2) == sum((s - mean) ** 2 for s in samples) / len(samples)


@pytest.mark.parametrize("limit", [1, 4, 8, 16])
def test_monotonic_vs_hypergeometric(limit):
    n = orders.COUNTS
    assert theory.chances(n, (0, 0, 27), limit) == 1 - theory.miss(511, 27, limit)
    earlier = theory.chances(n, (2, 4, 21), limit - 1)
    current = theory.chances(n, (2, 4, 21), limit)
    assert earlier <= current <= 1 - theory.miss(511, 27, limit)


def test_pruned_strategy():
    # An initial triple edit is superseded by two, then one. Filtered probes are free.
    assert orders.replay([0, 149, 500], [500, 499, 149, 150, 0], 3) == ([500, 149, 0], 0)
    assert orders.replay([0, 149, 500], [500, 499, 149, 150, 0], 2) == ([500, 149], 149)


def test_four_thousand_permutations():
    summary, data = runner.load(FOLDER)
    assert summary["mean_functional"] == pytest.approx(311.218971, abs=1e-6)
    assert summary["mean_minimal"] == pytest.approx(180.792594, abs=1e-6)
    assert summary["frozen"]["counts"] == [[35, 0, 0]] * 2
    assert summary["shared_order_sd"] > 10 * summary["independent_order_sd"]
    for stream in orders.FAMILIES:
        recorded = summary["series"][stream]
        assert 0.06 < recorded[1]["overall"]["le"] / orders.N < 0.09
        assert runner.inspect(data, stream, 43)["functional"] >= 27
        with pytest.raises(ValueError):
            runner.inspect(data, stream, -1)


def test_formula_against_all_cases():
    summary = runner.verify(FOLDER)
    assert summary["frozen"]["first"][:3] == [405, 11, 443]


@pytest.mark.parametrize(
    "counts,good,t",
    [((1, 2), (2, 0), 2), ((1, 2), (1,), 1), ((0, 1), (0, 1), -1), ((True, 1), (1, 1), 2)],
)
def test_invalid_counts(counts, good, t):
    with pytest.raises(ValueError):
        theory.chances(counts, good, t)
