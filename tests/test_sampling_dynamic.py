"""Synthetic checks for the hold-capacitor test. No simulator or data files."""

import json
import math
import unittest
from itertools import product

import numpy as np

from copperloop.multiplex import limits, nodal
from copperloop.sampling import dynamic

NORMAL = dict(hold_pf=12, ron_k=1, wait_us=40, window_us=32, gap_us=8, reads=2)
SLOW = dict(hold_pf=100, ron_k=10, wait_us=1, window_us=1, gap_us=1, reads=1)
FAST = dict(hold_pf=1, ron_k=1, wait_us=150, window_us=100, gap_us=50, reads=2)
POINT = ("balanced", ["isolated", 47, 100, 82, 100], 6)
SECOND = ("headroom", ["shunt", 120, 220, 1500, 470], 50)
CUTS = [0.15, 0.47, 0.79]


class TestDynamics(unittest.TestCase):
    def test_independent_replay(self):
        for fixture, schedule in product((POINT, SECOND), (SLOW, NORMAL, FAST)):
            result = dynamic.assess(*fixture, CUTS, schedule)
            self.assertEqual(result["corner_count"], 2048)
            self.assertEqual(result["trials"], 65536)
            for name, w in result["witnesses"].items():
                self.assertEqual(
                    set(w), {"corner", "samples", "schedule", "before", "after", "pre"}
                )
                self.assertEqual(len(w["samples"]), schedule["reads"])
                self.assertEqual(int(w["corner"]["id"][1:]) % 2, 0)
                replay = json.loads(json.dumps(w, allow_nan=False))
                replay["samples"] = None
                del replay["corner"]["dc"], replay["corner"]["tau_us"]
                np.testing.assert_allclose(
                    dynamic.measure_case(replay), w["samples"], atol=2e-14, rtol=0
                )
                h = w["samples"][-1][1]
                self.assertLessEqual(0, h)
                self.assertGreaterEqual(1, h)
                if name == "error":
                    self.assertEqual(result["max_error"], abs(w["corner"]["dc"][w["after"]][2] - h))
                else:
                    i = limits.ORDER.index(w["after"])
                    border = [-math.inf, *CUTS, math.inf]
                    self.assertEqual(
                        result["min_margin"], min(h - border[i], border[i + 1] - h) - 0.005
                    )

    def test_replay_all_stimuli(self):
        # Scalar DC divider and mode-amplitude replay, including the supply twins.
        schedule = dict(SLOW, reads=2, gap_us=7)
        expected = dynamic.assess(*POINT, CUTS, schedule)
        errors, margins = [], []
        for row in nodal.corners(*POINT):
            for before, after, pre in product(limits.ORDER, limits.ORDER, [0, 1]):
                probe = dict(
                    corner=row, before=before, after=after, pre=pre, schedule=schedule, samples=[]
                )
                h = dynamic.measure_case(probe)[-1][1]
                i = limits.ORDER.index(after)
                margin = math.inf
                if i:
                    margin = h - CUTS[i - 1]
                if i < 3:
                    margin = min(margin, CUTS[i] - h)
                margins.append(margin - 0.005)
                errors.append(abs(h - row["dc"][after][2]))
        self.assertEqual(len(errors), expected["trials"])
        self.assertAlmostEqual(max(errors), expected["max_error"], delta=3e-14)
        self.assertAlmostEqual(min(margins), expected["min_margin"], delta=3e-14)
        self.assertLess(expected["min_margin"], 0)

    def test_matrix_exponential(self):
        # Similarity by sqrt(C) makes the two-node RC operator symmetric.
        for cp, z, t in product((106, 600), (0.8, 1800), (SLOW, FAST, NORMAL)):
            ch = t["hold_pf"]
            a, b, c = 1000 / (z * cp), 1000 / (t["ron_k"] * cp), 1000 / (t["ron_k"] * ch)
            m = np.array([[-a - b, b], [c, -c]])
            root = np.diag(np.sqrt([cp, ch]))
            inv = np.linalg.inv(root)
            ev, v = np.linalg.eigh(root @ m @ inv)
            reference = inv @ v @ np.diag(np.exp(ev * t["window_us"])) @ v.T @ root
            actual = np.asarray(dynamic._transition(a, b, c, t["window_us"])).reshape(2, 2)
            np.testing.assert_allclose(actual, reference, atol=8e-13, rtol=0)

    def test_boundaries_and_memory(self):
        once = dynamic.assess(*POINT, CUTS, SLOW)
        twice = dynamic.assess(*POINT, CUTS, dict(SLOW, reads=2))
        self.assertGreater(once["max_error"], 0.9)
        self.assertLess(twice["max_error"], once["max_error"])
        once_later = dynamic.assess(*POINT, CUTS, dict(SLOW, gap_us=50))
        self.assertEqual(once["max_error"], once_later["max_error"])
        self.assertEqual(once["min_margin"], once_later["min_margin"])
        w = once["witnesses"]["error"]
        other = dynamic.measure_case(dict(w, before="00", after="00", pre=1))
        self.assertGreater(other[0][1], 0)
        self.assertGreater(other[0][0], 0)
        self.assertEqual(
            dynamic.measure_case(dict(w, before="00", after="00", pre=0)), [[0.0, 0.0]]
        )
        long = dynamic.assess(*POINT, CUTS, FAST)
        self.assertGreater(long["min_margin"], 0.08)  # a fake floor at zero would force a failure
        self.assertLess(long["max_error"], 1e-7)

    def test_contract(self):
        for field, (lo, hi) in dynamic._RANGES.items():
            for bad in (lo - 1, hi + 1, True, float(lo), "1"):
                with self.assertRaisesRegex(ValueError, "schedule"):
                    dynamic.assess(*POINT, CUTS, dict(NORMAL, **{field: bad}))
        for invalid in (None, dict(NORMAL, other=1), {}):
            with self.assertRaisesRegex(ValueError, "schedule"):
                dynamic.assess(*POINT, CUTS, invalid)
        for cuts in (
            [0.2, 0.2, 0.5],
            [0.1, math.nan, 0.8],
            [0, 0.3, 0.5],
            [0.1, 0.3, 1],
            [0.1, 0.2],
            None,
        ):
            with self.assertRaisesRegex(ValueError, "cuts"):
                dynamic.assess(*POINT, cuts, NORMAL)
        for pf in (-1, True, 1.1):
            with self.assertRaises(ValueError):
                dynamic.assess(*POINT[:2], pf, CUTS, NORMAL)
        w = dynamic.assess(*POINT, CUTS, NORMAL)["witnesses"]["error"]
        for bad in (dict(w, pre=True), dict(w, after="12"), dict(w, corner={}), dict(w, extra=0)):
            with self.assertRaises(ValueError):
                dynamic.measure_case(bad)


if __name__ == "__main__":
    unittest.main()
