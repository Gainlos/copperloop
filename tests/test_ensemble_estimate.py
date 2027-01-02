"""Proof checks against an independent Hanan-grid DP and real grid routes."""

from copy import deepcopy
from itertools import combinations, permutations, product
from random import Random

import pytest

from copperloop.chord import assembly, router
from copperloop.ensemble import estimate


def _hanan(points):
    """Tiny independent reference DP: merge subtrees and close Manhattan distances."""
    x, y = zip(*points, strict=True)
    grid = list(product(sorted(set(x)), sorted(set(y))))
    dist = [[abs(a - c) + abs(b - d) for c, d in grid] for a, b in grid]
    cost = {}
    for mask in range(1, 1 << len(points)):
        if mask.bit_count() == 1:
            node = grid.index(tuple(points[mask.bit_length() - 1]))
            cost[mask] = dist[node]
            continue
        combine = [10**6] * len(grid)
        left = (mask - 1) & mask
        while left:
            right = mask ^ left
            if left < right:
                for i, (a, b) in enumerate(zip(cost[left], cost[right], strict=True)):
                    combine[i] = min(combine[i], a + b)
            left = (left - 1) & mask
        cost[mask] = [min(c + d for c, d in zip(combine, row, strict=True)) for row in dist]
    return min(cost[(1 << len(points)) - 1])


def _sample(n, seed=7):
    rng = Random(seed)
    for k in range(n):
        slots = rng.sample(range(9), 9)
        diodes = [0] * 9
        for pos in rng.sample(range(9), k % 3):
            diodes[pos] = rng.choice((-1, 1))
        yield slots, diodes


def test_four_terminal_formula_including_ties_and_collinear_points():
    grid = list(product(range(3), range(3)))
    for points in combinations(grid, 4):
        assert estimate._tree(*points) == _hanan(points)
    line = [(0, 0), (1, 0), (3, 0), (4, 0)]
    assert estimate._tree(*line) == 4


def test_real_pad_locations_and_directions_match_independent_reference():
    for slots, ds in _sample(35):
        nets = assembly.plan(slots, ds)[-1]
        expected = sum(_hanan(pins) for pins in nets.values())
        assert estimate.lower(slots, ds) == expected
    assert estimate.lower(list(range(9)), [0] * 9) == 462


def test_actual_router_runs_and_respects_wire_bound():
    for slots, ds in [(list(range(9)), [0] * 9), *_sample(5)]:
        nets = assembly.plan(slots, ds)[-1]
        result = router.route(nets)
        assembly.validate(result, nets)
        steps = sum(abs(x1 - x2) + abs(y1 - y2) for _, _, x1, y1, x2, y2 in result["tracks"])
        assert estimate.lower(slots, ds) <= steps


def test_rank_is_a_distinct_streaming_top_k_invariant_to_order():
    items = list(_sample(1000))
    items = items + items[:50]
    saved = deepcopy(items)
    all_distinct = sorted(
        {(tuple(s), tuple(d)) for s, d in items}, key=lambda i: (estimate.lower(*i), *i)
    )
    for k in (0, 1, 11, 1002):
        desired = [(list(s), list(d)) for s, d in all_distinct[:k]]
        assert estimate.rank(iter(items), k) == desired
        assert estimate.rank(reversed(items), k) == desired
    assert items == saved


def test_materialize_lists_even_when_generator_reuses_buffers():
    expected = list(_sample(20))

    def stream():
        slots, ds = [], []
        for a, b in expected:
            slots[:] = a
            ds[:] = b
            yield slots, ds
        slots.clear()
        ds.clear()

    assert estimate.rank(stream(), 4) == estimate.rank(expected, 4)


@pytest.mark.parametrize("limit", [None, -1, 1.1, True])
def test_invalid_limits(limit):
    with pytest.raises(ValueError):
        estimate.rank([], limit)


@pytest.mark.parametrize(
    "slot,direction",
    [
        ([0] * 9, [0] * 9),
        ([True, 0, 2, 3, 4, 5, 6, 7, 8], [0] * 9),
        (list(range(9)), [True] + [0] * 8),
        (list(range(9)), [1, 1, -1] + [0] * 6),
        (list(range(9)), [2] + [0] * 8),
        (list(range(9)), [0] * 8),
    ],
)
def test_invalid_boards(slot, direction):
    with pytest.raises(ValueError):
        estimate.lower(slot, direction)
    with pytest.raises(ValueError):
        estimate.rank([(slot, direction)], 1)


def _labels(items):
    for slots, ds in items:
        for rows in permutations(range(3)):
            for cols in permutations(range(3)):
                direct = [3 * rows[s // 3] + cols[s % 3] for s in slots]
                yield direct, ds
                yield [3 * (s % 3) + s // 3 for s in direct], ds


def test_orbits_equal_all_labeled_candidates_even_with_duplicate_classes():
    items = list(_sample(27))
    items += list(_labels(items[:1]))
    all_items = list(_labels(items))
    for k in (0, 1, 12, 36, 37, 80, 2000):
        expected = estimate.rank(all_items, k)
        assert estimate.rank_orbits(iter(items), k) == expected
        assert estimate.rank_orbits(reversed(items), k) == expected


def test_labels_only_share_bounds_within_one_orientation():
    observed = set()
    for item in _sample(16):
        labeled = list(_labels([item]))
        assert len(labeled) == 72
        direct = {estimate.lower(*x) for x in labeled[::2]}
        transposed = {estimate.lower(*x) for x in labeled[1::2]}
        assert len(direct) == len(transposed) == 1
        observed.add(direct != transposed)
    assert True in observed


def test_empty_and_invalid_orbits():
    assert estimate.rank_orbits([], 3) == []
    assert estimate.rank_orbits(iter([(None, None)]), 0) == []
    for limit in (True, -1, 0.2, None):
        with pytest.raises(ValueError):
            estimate.rank_orbits([], limit)
    with pytest.raises(ValueError):
        estimate.rank_orbits([([0] * 9, [0] * 9)], 1)
    with pytest.raises(ValueError):
        estimate.rank_orbits([([False, *range(1, 9)], [0] * 9)], 1)
