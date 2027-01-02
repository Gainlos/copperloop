"""Independent checks for the ideal digital matrix. No circuit simulation."""

import json
import unittest
from collections import Counter
from itertools import combinations
from math import factorial

from copperloop.chord.matrix import actions, evaluate, fixed_bound, pairs, signature, strong


def directions(*sites):
    return [int(k in sites) for k in range(9)]


def closure(slots, diodes, keys):
    # Forward transitive closure, independent of the reverse flood implementation.
    graph = [[False] * 6 for _ in range(6)]
    for key in keys:
        row, column = divmod(slots[key], 3)
        column += 3
        if diodes[key] != -1:
            graph[column][row] = True
        if diodes[key] != 1:
            graph[row][column] = True
    for pivot in range(6):
        for src in range(6):
            if graph[src][pivot]:
                for dst in range(6):
                    graph[src][dst] |= graph[pivot][dst]
    return "".join("0" if graph[c][r] else "1" for r in range(3) for c in range(3, 6))


def rectangle_histogram():
    """Independent count without row/column symmetry reduction.

    At most three pressed switches can form a phantom path. It needs three
    consecutive edges, the middle one traversed backwards. Two distinct
    triples with the given modifiers collide precisely if BOTH competing
    middle switches are bidirectional. The two slots are the cross-products
    of the modifiers' rows and columns (the modifiers themselves if aligned).
    """
    counts = Counter()
    for size in range(3):
        for sites in combinations(range(9), size):
            passing = []
            for a, b in combinations(range(9), 2):
                cross_a = 3 * (a // 3) + b % 3
                cross_b = 3 * (b // 3) + a % 3
                if cross_a in sites or cross_b in sites:
                    passing.append((a, b))
            for group in combinations(range(9), 4):
                hits = sum((a in group) == (b in group) for a, b in passing)
                counts[hits] += factorial(4) * factorial(5)
    counts[0] += (9 + 3 * 36) * factorial(9)
    return {str(k): n for k, n in counts.items()}


class MatrixTests(unittest.TestCase):
    def test_population(self):
        self.assertEqual(len(pairs()), 16)
        self.assertEqual(len(set(pairs())), 16)
        for p in pairs():
            self.assertEqual(p[0] < 4, p[1] < 4)
            allowed = actions(p)
            self.assertEqual(len(set(allowed)), 53)
            self.assertEqual(Counter(map(len, allowed)), {0: 1, 1: 9, 2: 36, 3: 7})
            self.assertTrue(all(set(p) <= set(keys) for keys in allowed if len(keys) == 3))

    def test_bit_order_polarity_collision_and_full_readout(self):
        slots = list(range(9))
        self.assertEqual(signature(slots, directions(), ()), "111111111")
        self.assertEqual(signature(slots, directions(2), (2,)), "110111111")
        reverse = directions(2)
        reverse[2] = -1
        self.assertEqual(signature(slots, reverse, (2,)), "111111111")
        self.assertEqual(
            evaluate(slots, reverse, (4, 5))["counterexample"],
            dict(first=[], second=[2], signature="111111111"),
        )
        failed = evaluate(slots, directions(), (0, 1))
        self.assertFalse(failed["ok"])
        self.assertEqual(
            failed["counterexample"],
            dict(first=[0, 1, 3], second=[0, 1, 4], signature="001001111"),
        )
        self.assertEqual(len(failed["readings"]), 53)
        self.assertEqual(json.loads(json.dumps(failed)), failed)

    def test_signature_against_forward_closure(self):
        slots = [4, 8, 3, 1, 0, 6, 5, 2, 7]
        for signs in (directions(), directions(1, 4), [0, -1, 0, 1, 0, 0, 0, 0, 0]):
            for mask in range(512):
                keys = [k for k in range(9) if mask & (1 << k)]
                self.assertEqual(signature(slots, signs, keys), closure(slots, signs, keys))

    def test_single_diode_strategy(self):
        for pair in pairs():
            slots, diodes = strong(pair)
            self.assertEqual(slots, list(range(9)))
            self.assertEqual(diodes.count(1), 1)
            result = evaluate(slots, diodes, pair)
            self.assertTrue(result["ok"])
            self.assertIsNone(result["counterexample"])
            table = {row["signature"]: tuple(row["keys"]) for row in result["readings"]}
            self.assertEqual(len(table), 53)
            for keys in actions(pair):
                self.assertEqual(table[closure(slots, diodes, keys)], keys)
            # Decodability is weaker than "never a fourth low bit".
            self.assertTrue(any(value.count("0") == 4 for value in table))
            self.assertFalse(evaluate(slots, directions(), pair)["ok"])

    def test_fixed_ceiling_and_witness(self):
        report = fixed_bound()
        self.assertEqual(report["histogram"], rectangle_histogram())
        self.assertEqual(report["tasks"], 16)
        self.assertEqual(report["hardware"], (1 + 18 + 4 * 36) * factorial(9))
        self.assertEqual(report["reversed"], 42_456_960)
        self.assertEqual(report["maximum"], 11)
        self.assertEqual(report["histogram"]["11"], 103_680)
        self.assertEqual([row["maximum"] for row in report["classes"]], [0, 8, 9, 9, 11])
        self.assertTrue(all(sum(row["histogram"].values()) == 126 for row in report["classes"]))
        witness = report["witness"]
        for pair in pairs():
            values = [closure(witness["slots"], witness["diodes"], keys) for keys in actions(pair)]
            outcome = "passed" if len(set(values)) == 53 else "failed"
            self.assertIn(list(pair), witness[outcome])
        self.assertEqual(len(witness["passed"]), 11)
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_two_hardware_templates_cover_all(self):
        # This separate control changes hardware between orders.
        a = (list(range(9)), directions(0, 8))
        b = ([0, 1, 3, 2, 4, 5, 6, 7, 8], directions(4, 7))
        passed_a = {p for p in pairs() if evaluate(*a, p)["ok"]}
        passed_b = {p for p in pairs() if evaluate(*b, p)["ok"]}
        self.assertEqual((len(passed_a), len(passed_b)), (10, 8))
        self.assertEqual(passed_a | passed_b, set(pairs()))

    def test_validation(self):
        slots = list(range(9))
        for bad in ([0] * 9, [False, *slots[1:]], [*slots[:-1], 9], slots[:-1], tuple(slots)):
            with self.assertRaises(ValueError):
                signature(bad, directions(), ())
        for bad in (directions(0, 1, 2), [True] + [0] * 8, [2] * 9, []):
            with self.assertRaises(ValueError):
                evaluate(slots, bad, (0, 1))
        for bad in ([0, 1], (1, 0), (1, 4), (1, 1), (False, 1), (4, 9)):
            with self.assertRaises(ValueError):
                strong(bad)
        for bad in ((1, 1), (-1,), [True], (9,), None):
            with self.assertRaises(ValueError):
                signature(slots, directions(), bad)


if __name__ == "__main__":
    unittest.main()
