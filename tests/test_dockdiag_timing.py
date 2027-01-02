"""Synthetic boundaries for a hypothetical boxcar ADC. No project data."""

import unittest
from decimal import Decimal
from fractions import Fraction as F

from copperloop.dockdiag.timing import assess, microamps, sweep


class TimingTests(unittest.TestCase):
    def test_nominal_and_synthetic_clock_tolerance(self):
        nominal = assess(2350, (0, 0))
        self.assertEqual(nominal["max_period_us"], F(10000, 33))
        self.assertEqual(nominal["threshold_us"], F(79000, 33))
        self.assertEqual(nominal["margin_us"], F(1450, 33))
        self.assertTrue(nominal["guaranteed"])
        # An illustrative 10% rate reduction, not a tolerance specification.
        slow = assess(2350, (-0.10, Decimal("0.06")))
        self.assertEqual(slow["max_period_us"], F(100000, 297))
        self.assertEqual(slow["min_period_us"], F(1000000, 3498))
        self.assertEqual(slow["margin_us"], F(-6950, 297))
        self.assertFalse(slow["guaranteed"])

    def test_deadline_equality_for_all_boundary_rules(self):
        period = F(10000, 33)
        threshold = 3000 - 2 * period
        for start, deadline, guaranteed in (
            (True, True, True),
            (True, False, True),
            (False, True, True),
            (False, False, False),
        ):
            with self.subTest(start=start, deadline=deadline):
                options = dict(start_inclusive=start, deadline_inclusive=deadline)
                at = assess(threshold, (0, 0), **options)
                self.assertEqual(at["supremum_us"], 3000)
                self.assertEqual(at["margin_us"], 0)
                self.assertIs(at["attained"], not start)
                self.assertIs(at["guaranteed"], guaranteed)
                observed = sweep(threshold, (0, 0), 127, **options)
                self.assertEqual(observed["missed_phases"], int(not guaranteed))
                epsilon = F(1, 10**9)
                self.assertTrue(assess(threshold - epsilon, (0, 0), **options)["guaranteed"])
                self.assertFalse(assess(threshold + epsilon, (0, 0), **options)["guaranteed"])

    def test_grid_converges_to_exact_supremum(self):
        for t, interval in (
            (0, (0, 0)),
            (F(1, 9), (F(-1, 13), F(1, 7))),
            (Decimal("2400.00001"), (-0.01, 0.04)),
            (3000, (0.025, 0.05)),
        ):
            for inclusive in (True, False):
                bound = assess(t, interval, start_inclusive=inclusive)
                period = bound["max_period_us"]
                for n in (1, 7, 32, 1024):
                    observed = sweep(t, interval, n, start_inclusive=inclusive)
                    gap = bound["supremum_us"] - observed["latest_us"]
                    self.assertEqual(gap, period / n if inclusive else 0)
                    self.assertEqual(observed["margin_us"], bound["margin_us"] + gap)
                    self.assertTrue(0 <= observed["worst_phase_us"] < period)

    def test_coarse_sweep_can_miss_an_overrun(self):
        t = F(79000, 33) + 1
        self.assertFalse(assess(t, (0, 0))["guaranteed"])
        self.assertEqual(sweep(t, (0, 0), 128)["missed_phases"], 0)
        self.assertEqual(sweep(t, (0, 0), 1024)["missed_phases"], 3)

    def test_current_conversion(self):
        for word, expected in (
            (0x0000, 0),
            (0x0010, 625),
            (0xFFF0, -625),
            (0x0640, 62500),
            (0xF9C0, -62500),
            (0x7FF0, 1279375),
            (0x8000, -1280000),
        ):
            self.assertEqual(microamps(word), expected)
        for code in range(-2048, 2048):
            word = int.from_bytes((code * 16).to_bytes(2, "big", signed=True), "big")
            self.assertEqual(microamps(word), code * 625)

    def test_invalid_inputs(self):
        for t in (-1, True, "100", float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                assess(t, (0, 0))
        for interval in ((0, -0.1), (-1, 0), (False, 0), (0,), None, (0, float("inf"))):
            with self.assertRaises(ValueError):
                assess(0, interval)
        with self.assertRaises(ValueError):
            assess(0, (0, 0), start_inclusive=1)
        for n in (0, True, 0.5, 100001):
            with self.assertRaises(ValueError):
                sweep(12, (0, 0), n)
        for word in (-1, 0x10000, True, 3.2, b"00", 0x8001):
            with self.assertRaises(ValueError):
                microamps(word)


if __name__ == "__main__":
    unittest.main()
