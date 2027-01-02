"""Independent finite checks using electrical reachability and row partitions."""

import json
import unittest
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
from math import comb, factorial

from copperloop.ensemble.solver import expand, iter_feasible, iter_obstructions, solve

KEYS = range(9)
PAIRS = tuple(combinations(KEYS, 2))
ACTIONS = [s for n in range(4) for s in combinations(KEYS, n)]
TRIPLE_BIT = {triple: 1 << i for i, triple in enumerate(combinations(KEYS, 3))}
SITES = [s for n in range(3) for s in combinations(KEYS, n)]


def _scan(keys, diodes):
    """Physical slots use vertices 0..2 for rows and 3..5 for columns."""
    edges = []
    for slot in keys:
        r, c = divmod(slot, 3)
        edges.append((3 + c, r))
        if slot not in diodes:
            edges.append((r, 3 + c))
    reading = []
    for c in range(3, 6):
        reachable = {c}
        while True:
            new = {v for u, v in edges if u in reachable} - reachable
            if not new:
                break
            reachable.update(new)
        reading.extend(row in reachable for row in range(3))
    return tuple(reading)


@lru_cache(maxsize=1)
def _collisions():
    """Enumerate actual signature collisions over all physical actions.

    Map each conflicting pair of actions to all diode sets that cause it.
    No rectangle criterion or placement generator from solver.py is used.
    """
    result = defaultdict(int)
    for index, sites in enumerate(SITES):
        by_reading = defaultdict(list)
        for action in ACTIONS:
            by_reading[_scan(action, sites)].append(action)
        for group in by_reading.values():
            for a, b in combinations(group, 2):
                assert len(a) == len(b) == 3
                result[TRIPLE_BIT[a] | TRIPLE_BIT[b]] |= 1 << index
    return dict(result)


@lru_cache(maxsize=1)
def _axes():
    """Partition keys independently into three triples for each axis."""
    labels = []
    for a in combinations(range(1, 9), 2):
        rest = sorted(set(KEYS) - {0, *a})
        for b in combinations(rest[1:], 2):
            labels.append(
                tuple(0 if k in (0, *a) else 1 if k in (rest[0], *b) else 2 for k in KEYS)
            )
    assert len(labels) == 280
    placements = []
    for rows, cols in combinations(labels, 2):
        slots = tuple(3 * rows[k] + cols[k] for k in KEYS)
        if len(set(slots)) == 9:
            placements.append(slots)
    assert len(placements) == 5040
    return placements


def _oracle(order):
    """Independent action and diode masks for every unordered axis pairing."""
    collisions = list(_collisions().items())
    triples = {}
    for a, b in PAIRS:
        bits = sum(bit for triple, bit in TRIPLE_BIT.items() if a in triple and b in triple)
        triples[a, b] = triples[b, a] = bits
    sizes = [sum(1 << i for i, sites in enumerate(SITES) if len(sites) == n) for n in range(3)]
    counts = [0, 0, 0]
    for slots in _axes():
        allowed = 0
        for a, b in order:
            allowed |= triples[slots[a], slots[b]]
        forbidden = 0
        for both, invalid in collisions:
            if allowed & both == both:
                forbidden |= invalid
        for n, mask in enumerate(sizes):
            counts[n] += (mask & ~forbidden).bit_count()
    return counts


def _neighbors(edges):
    return tuple(frozenset(y for edge in edges if x in edge for y in edge if y != x) for x in KEYS)


def _maps(edges, other, *, first):
    """Exact graph isomorphisms, skipping identical isolated-vertex branches."""
    a, b = _neighbors(edges), _neighbors(other)
    vertices = sorted((x for x in KEYS if a[x]), key=lambda x: -len(a[x]))
    if sorted(map(len, a)) != sorted(map(len, b)):
        return 0

    def visit(mapping):
        if len(mapping) == len(vertices):
            return factorial(9 - len(vertices))
        x = vertices[len(mapping)]
        count = 0
        for y in KEYS:
            if y in mapping.values() or len(a[x]) != len(b[y]):
                continue
            if all((u in a[x]) == (v in b[y]) for u, v in mapping.items()):
                count += visit(mapping | {x: y})
                if first and count:
                    break
        return count

    return visit({})


def order_classes(max_pairs=5):
    """Grow one edge at a time and merge by exact key relabeling."""
    groups = [()]
    for _ in range(max_pairs):
        next_groups = []
        for previous in groups:
            for edge in PAIRS:
                if edge not in previous:
                    candidate = tuple(sorted((*previous, edge)))
                    if not any(_maps(candidate, old, first=True) for old in next_groups):
                        next_groups.append(candidate)
        groups = sorted(next_groups)
        yield groups


def _unique(slots, diodes, order):
    sites = {slots[k] for k in KEYS if diodes[k]}
    permitted = [
        keys for keys in ACTIONS if len(keys) < 3 or any(a in keys and b in keys for a, b in order)
    ]
    signatures = {_scan([slots[k] for k in keys], sites) for keys in permitted}
    return len(signatures) == len(permitted)


class SolverTests(unittest.TestCase):
    def test_controls(self):
        self.assertEqual(solve([])["counts"], [362880, 3265920, 13063680])
        self.assertEqual(solve([(0, 1)])["counts"], [0, 725760, 5443200])
        # Every pair can pass alone on this board, yet two permitted triples
        # from different modifier pairs collide if the decoder is shared.
        slots = list(KEYS)
        diodes = [int(k in {0, 4}) for k in KEYS]
        order = [(0, 1), (3, 4)]
        self.assertTrue(all(_unique(slots, diodes, [p]) for p in order))
        self.assertFalse(_unique(slots, diodes, order))
        self.assertEqual(_scan((0, 1, 4), (0, 4)), _scan((0, 3, 4), (0, 4)))
        full = solve(PAIRS)
        self.assertEqual(full["actions"], 130)
        self.assertEqual(full["blocked_by_rectangle"], 5040)
        self.assertEqual(full["counts"], [0, 0, 0])

    def test_all_graph_shapes_through_five_pairs(self):
        impossible = []
        expected_orders = [
            {1: 36},
            {1: 630},
            {1: 5292, 2: 1848},
            {1: 378, 2: 58527},
            {2: 369432, None: 7560},
        ]
        for n, groups in enumerate(order_classes(), 1):
            self.assertEqual(len(groups), [1, 2, 5, 11, 25][n - 1])
            labeled = Counter()
            for edges in groups:
                result = solve(edges)
                oracle = _oracle(edges)
                self.assertEqual(result["representatives"], oracle, edges)
                self.assertEqual(result["counts"], [72 * x for x in oracle])
                minimum = next((i for i, k in enumerate(oracle) if k), None)
                self.assertEqual(result["minimum"], minimum)
                labeled[minimum] += factorial(9) // _maps(edges, edges, first=False)
                self.assertEqual(json.loads(json.dumps(result)), result)
                expected_actions = sum(
                    len(s) < 3 or any(a in s and b in s for a, b in edges) for s in ACTIONS
                )
                self.assertEqual(result["actions"], expected_actions)
                if not any(oracle):
                    self.assertIsNone(result["witness"])
                    impossible.append(edges)
                else:
                    witness = result["witness"]
                    self.assertTrue(_unique(witness["slots"], witness["diodes"], edges))
                    self.assertEqual(sum(witness["diodes"]), result["minimum"])
                    self.assertEqual(
                        next(iter_feasible(edges, result["minimum"])),
                        (witness["slots"], witness["diodes"]),
                    )
            self.assertEqual(labeled.total(), comb(36, n))
            self.assertEqual(labeled, expected_orders[n - 1])
        self.assertEqual(
            impossible,
            [
                ((0, 1), (0, 2), (1, 2), (3, 4), (5, 6)),
                ((0, 1), (0, 2), (3, 4), (5, 6), (7, 8)),
            ],
        )

    def test_impossibility_certificates(self):
        for order in (
            [(0, 1), (0, 2), (1, 2), (3, 4), (5, 6)],
            [(0, 1), (0, 2), (3, 4), (5, 6), (7, 8)],
        ):
            seen = set()
            for slots, conflicts in iter_obstructions(order):
                seen.add(tuple(slots))
                covered = 0
                for pair_of_actions in conflicts:
                    key = 0
                    for action in pair_of_actions:
                        self.assertTrue(any(a in action and b in action for a, b in order))
                        key |= TRIPLE_BIT[tuple(sorted(slots[k] for k in action))]
                    covered |= _collisions()[key]
                self.assertEqual(covered.bit_count(), 46)
            self.assertEqual(len(seen), 5040)

    def test_orbits_iterate_without_duplicates(self):
        order = [(0, 1), (0, 2), (0, 3), (1, 2), (4, 5)]
        self.assertEqual(solve(order)["counts"], [0, 0, 1728])
        self.assertEqual(list(iter_feasible(order, 1)), [])
        unique = set()
        representatives = list(iter_feasible(order))
        self.assertEqual(len(representatives), 24)
        for slots, diodes in representatives:
            orbit = list(expand(slots, diodes))
            self.assertEqual(len(orbit), 72)
            self.assertTrue(_unique(slots, diodes, order))
            for a, b in orbit:
                unique.add((tuple(a), tuple(b)))
        self.assertEqual(len(unique), 1728)
        for a, b in expand(*representatives[0]):
            self.assertTrue(_unique(a, b, order))

    def test_normalization_and_validation(self):
        edges = [(0, 8), (6, 7), (1, 5)]
        self.assertEqual(solve(edges), solve([[5, 1], [8, 0], [7, 6]]))
        self.assertEqual(solve(edges), solve({(6, 7), (8, 0), (1, 5)}))
        for invalid in (
            [(0, 1), (1, 0)],
            [(1, 1)],
            [(0, 9)],
            [(-1, 2)],
            [(True, 2)],
            [(0, 1.0)],
            [(0,)],
            [(0, 1, 2)],
            ["01"],
            (0, 1),
            None,
            {},
            "",
        ):
            with self.subTest(order=invalid), self.assertRaises(ValueError):
                solve(invalid)
        for count in (3, False, 1.0):
            with self.assertRaises(ValueError):
                next(iter_feasible(edges, count))
        with self.assertRaises(ValueError):
            next(expand(list(KEYS), [0] * 8 + [-1]))


if __name__ == "__main__":
    unittest.main()
