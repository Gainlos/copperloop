"""Synthetic controls and exact scalar replay for the discrete comparator model."""

import json
import math
import unittest
from fractions import Fraction
from itertools import product

import numpy as np

from copperloop.comparator import behavior as b

EXAMPLES = (
    (b.PUSH, 0, 512, True, (0.9976, 0.9995, 0.0003, 0.5583, 0.5759, 0.4240, 0.4414, 0.0046)),
    (b.DRAIN, 0, 1024, False, (0.0935, 0.1101, 0.0003, 0.4396, 0.4586, 0.4240, 0.4414, 0.0046)),
    (b.DRAIN, 10, 2048, True, (0.8937, 0.9044, 0.0200, 0.5448, 0.5633, 0.4247, 0.4440, 0.3526)),
    (b.DRAIN, 100, 2048, False, (0.4831, 0.5136, 0.0023, 0.4912, 0.5114, 0.4241, 0.4417, 0.0396)),
    (b.DRAIN, 2.2, 2048, False, (0.9742, 0.9771, 0.0842, 0.5553, 0.5729, 0.4269, 0.4524, 1.5588)),
)
REFERENCE = [b.DRAIN, 100, 100, 330, 10]


def nominal():
    return dict(
        part=b.DRAIN,
        v=3.3,
        rt=100000.0,
        rb=100000.0,
        rf=330000.0,
        ru=0.0,
        rl=100000.0,
        rd=100.0,
        off=0.0,
        ib=0.0,
        offset=0.0,
        hyst=0.007,
    )


def _independent_endpoints(part, pullup):
    # Separate construction from the vector grid. Use the published standard
    # divider and feedback values with the 100 kOhm external resistance.
    axes = dict(
        v=(3.135, 3.465),
        rt=(99000.0, 101000.0),
        rb=(99000.0, 101000.0),
        rf=(326700.0, 333300.0),
        ru=(pullup * 990, pullup * 1010) if pullup else (0.0,),
        rl=(95000.0, 105000.0),
        rd=(50.0, 200.0),
        off=(0.0, 2e-7) if part == b.DRAIN else (0.0,),
        ib=(-2e-9, 2e-9),
        offset=(-0.008, 0.008),
        hyst=(0.002, 0.017),
    )
    for vals in product(*axes.values()):
        yield dict(part=part, **dict(zip(axes, vals, strict=True)))


class ComparatorTests(unittest.TestCase):
    def test_known_examples(self):
        for part, pullup, count, passes, outputs in EXAMPLES:
            res = b.assess([part, 100, 100, 330, pullup])
            self.assertEqual(res["status"], "pass" if passes else "failed")
            self.assertEqual(res["count"], count)
            self.assertEqual(all(res["checks"].values()), passes)
            bounds = res["bounds"]
            expected = [
                *bounds["high"],
                bounds["low"][1],
                *bounds["rise"],
                *bounds["fall"],
                bounds["sink_ma"][1],
            ]
            np.testing.assert_allclose(outputs, expected, atol=5.001e-5, rtol=0)
            self.assertEqual(res, json.loads(json.dumps(res, allow_nan=False)))
        high_current = b.assess([b.DRAIN, 100, 100, 330, 2.2])
        self.assertEqual([k for k, v in high_current["checks"].items() if not v], ["sink"])
        missing = b.assess([b.DRAIN, 100, 100, 330, 0])
        self.assertFalse(missing["checks"]["high"])
        self.assertFalse(missing["checks"]["window"])
        self.assertFalse(missing["checks"]["steps"])

    def test_no_pullup_does_not_force_one_or_zero(self):
        case = nominal()
        y = b.scalar(case)
        self.assertEqual(y["high_v"], 0.34375)
        self.assertLess(y["high_v"], case["v"] * 0.7)
        self.assertEqual(y["steps"], [1, 0, 0, 0, 1])
        leak = b.scalar(dict(case, off=2e-7))
        self.assertLess(leak["high_v"], y["high_v"])
        self.assertEqual(leak["low_v"], y["low_v"])
        self.assertEqual(leak["sink_a"], y["sink_a"])
        draw = b.scalar(dict(case, ib=2e-9))
        self.assertLess(draw["ref_high_v"], y["ref_high_v"])
        self.assertLess(draw["ref_low_v"], y["ref_low_v"])

    def test_memory_and_equality(self):
        # The two driven branches are symmetric, so rising threshold = VDD/2.
        row = dict(
            nominal(),
            part=b.PUSH,
            v=1.0,
            rt=1.0,
            rb=1.0,
            rf=1.0,
            rd=1.0,
            rl=1.0,
            offset=-0.001,
            hyst=0.002,
        )
        y = b.scalar(row)
        self.assertEqual(y["rise_v"], 0.5)
        self.assertEqual(y["steps"], [1, 1, 0, 0, 1])
        # A real but sub-ULP change must not be treated as equality.
        below = b.scalar(dict(row, offset=math.nextafter(-0.001, -math.inf)))
        self.assertEqual(below["steps"], [1, 0, 0, 0, 1])
        with self.assertRaisesRegex(ValueError, "unstable"):
            b.scalar(dict(nominal(), off=1.0))

    def test_all_standard_corners_scalar_replay(self):
        for part, pullup, count, passes, _ in EXAMPLES:
            report = b.assess([part, 100, 100, 330, pullup])
            values = []
            for corner in _independent_endpoints(part, pullup):
                # Only integer-ohm grid points are used in this sweep.
                corner["ru"] = float(round(corner["ru"]))
                y = b.scalar(corner)
                v = corner["v"]
                values.append(
                    [
                        y["high_v"] / v,
                        y["low_v"] / v,
                        y["ref_high_v"] / v,
                        y["ref_low_v"] / v,
                        y["rise_v"] / v,
                        y["fall_v"] / v,
                        (y["rise_v"] - y["fall_v"]) / v,
                        1000 * y["sink_a"],
                        int(y["steps"] == [1, 1, 0, 0, 1]),
                    ]
                )
            self.assertEqual(len(values), count)
            low, high = np.min(values, axis=0), np.max(values, axis=0)
            for i, k in enumerate(
                ("high", "low", "ref_high", "ref_low", "rise", "fall", "window", "sink_ma")
            ):
                np.testing.assert_allclose(
                    report["bounds"][k], [low[i], high[i]], rtol=1e-14, atol=1e-15
                )
            self.assertEqual(report["checks"]["steps"], bool(low[-1]))
            self.assertEqual(
                passes,
                all(
                    (
                        low[0] >= 0.7,
                        high[1] <= 0.3,
                        low[2] >= 0,
                        high[2] <= 1,
                        low[3] >= 0,
                        high[3] <= 1,
                        low[4] >= 0.54,
                        high[4] <= 0.59,
                        low[5] >= 0.41,
                        high[5] <= 0.46,
                        low[6] >= 0.10,
                        high[6] <= 0.15,
                        high[7] <= 0.5,
                        low[8] == 1,
                    )
                ),
            )

    def test_witnesses_and_push_pull_with_ru(self):
        for part, load, ru in product(b.PARTS, b.LOADS, (0, 8.2)):
            d = [part, 82, 120, 270, ru]
            report = b.assess(d, load)
            self.assertEqual(report["count"], (512 if part == b.PUSH else 1024) * (2 if ru else 1))
            self.assertEqual(len(report["witnesses"]), 2 * len(report["bounds"]) + 1)
            for label, record in report["witnesses"].items():
                self.assertEqual(set(record), {"corner", "prediction"})
                case = record["corner"]
                self.assertIn(case["ru"], (8118.0, 8282.0) if ru else (0.0,))
                self.assertEqual(case["part"], part)
                self.assertIn(case["rl"], (load * 950, load * 1050))
                if part == b.PUSH:
                    self.assertEqual(case["off"], 0.0)
                y = b.scalar(case)
                self.assertEqual(y, record["prediction"])
                if label == "steps":
                    self.assertEqual(y["steps"] == [1, 1, 0, 0, 1], report["checks"]["steps"])
                    continue
                name, direction = label.rsplit("_", 1)
                v = case["v"]
                if name == "window":
                    actual = (y["rise_v"] - y["fall_v"]) / v
                elif name == "sink_ma":
                    actual = 1000 * y["sink_a"]
                else:
                    actual = y[name + "_v"] / v
                self.assertAlmostEqual(
                    actual, report["bounds"][name][int(direction == "max")], delta=1e-15
                )

    def test_precise_current_limit(self):
        initial = b.assess(REFERENCE)
        peak = initial["bounds"]["sink_ma"][1]
        peak_exact = 1000 * b._exact(initial["witnesses"]["sink_ma_max"]["corner"])["sink_a"]
        for limit in (math.nextafter(peak, 0), peak, math.nextafter(peak, math.inf)):
            report = b.assess(REFERENCE, current_limit_ma=limit)
            self.assertEqual(report["checks"]["sink"], peak_exact <= Fraction(str(limit)))
        self.assertEqual(
            b.assess(REFERENCE, current_limit_ma=math.nextafter(peak, 0))["status"], "failed"
        )
        self.assertEqual(
            b.assess(REFERENCE, current_limit_ma=math.nextafter(peak, math.inf))["status"], "pass"
        )

    def test_malformed_inputs(self):
        for bad in (
            None,
            (),
            REFERENCE + ["extra"],
            [b.PUSH, True, 100, 330, 10],
            ["TLV7041SDBVR", 100, 100, 330, 0],
            [*REFERENCE[:4], False],
            [*REFERENCE[:4], float("inf")],
            [*REFERENCE[:4], math.nan],
        ):
            with self.assertRaises(ValueError):
                b.assess(bad)
        for invalid in (0, False, -0.1, None, math.inf, math.nan, "100", 10**500):
            with self.assertRaises(ValueError):
                b.assess(REFERENCE, current_limit_ma=invalid)
            with self.assertRaises(ValueError):
                b.assess(REFERENCE, load_k=invalid)
        for row in (
            dict(nominal(), hyst=-1),
            dict(nominal(), v=0),
            dict(nominal(), part=b.PUSH, off=2e-7),
            dict(nominal(), steps=[]),
            dict(nominal(), off=float("nan")),
            dict(nominal(), ru=True),
        ):
            with self.assertRaises(ValueError):
                b.scalar(row)


if __name__ == "__main__":
    unittest.main()
