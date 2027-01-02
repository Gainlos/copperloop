"""Synthetic participant checks. No external files, simulation or scorer dependencies."""

import json
import unittest
from itertools import product

import numpy as np

from copperloop.comparator import circuit

START = ["TLV7031DBVR", 100, 100, 330, 0]


def request(mode="joint", loads=None, initial=None, budget=12_288_000):
    return {
        "mode": mode,
        "loads": [[100, 0.5]] if loads is None else loads,
        "initial": START.copy() if initial is None else initial,
        "budget": budget,
    }


def scalar_score(r, loads, nominal):
    """Independent scalar divider reduction for checking the vectorized KCL search."""
    rt, rb, rf, ru = (value * 1000 for value in r)
    tol = (0.99, 1.01)
    score = 1.0
    for k, limit in loads:
        if nominal:
            rows = [(3.3, 1, 1, 1, 1, 1, 100, 0, 0, 0, 0.007)]
        else:
            rows = product(
                (3.135, 3.465),
                tol,
                tol,
                tol,
                tol if ru else (1,),
                (0.95, 1.05),
                (50, 200),
                (0, 2e-7),
                (-2e-9, 2e-9),
                (-0.008, 0.008),
                (0.002, 0.017),
            )
        for v, t, b, f, u, load_scale, rd, off, ib, offset, h in rows:
            divider = 1 / (1 / (rt * t) + 1 / (rb * b))
            e = divider * (v / (rt * t) - ib)
            gain = divider / (rf * f + divider)
            gu = 1 / (ru * u) if ru else 0
            g = 1 / (rf * f + divider)
            conductance = g + gu + 1 / (k * 1000 * load_scale)
            supply = e * g + v * gu
            high = (supply - off) / conductance
            low = supply / (conductance + 1 / rd)
            ref_high, ref_low = e + gain * (high - e), e + gain * (low - e)
            up = (ref_high + offset + h / 2) / v
            down = (ref_low + offset - h / 2) / v
            width = up - down
            # The rise and fall bands strictly imply the expected history.
            score = min(
                score,
                ref_low / v,
                1 - ref_high / v,
                (high / v - 0.70) / 0.30,
                (0.30 - low / v) / 0.30,
                1 - low / rd * 1000 / limit,
                (up - 0.54) / 0.05,
                (0.59 - up) / 0.05,
                (down - 0.41) / 0.05,
                (0.46 - down) / 0.05,
                (width - 0.10) / 0.05,
                (0.15 - width) / 0.05,
            )
            if score < 0:
                return None
    return score


class Physics(unittest.TestCase):
    def test_public_examples(self):
        # The published rounded ranges use a 100 kOhm load.
        for ru, high, low_max, rise, fall, sink in (
            (0, [0.0935, 0.1101], 0.0003, [0.4396, 0.4586], [0.4240, 0.4414], 0.0046),
            (10, [0.8937, 0.9044], 0.0200, [0.5448, 0.5633], [0.4247, 0.4440], 0.3526),
            (100, [0.4831, 0.5136], 0.0023, [0.4912, 0.5114], [0.4241, 0.4417], 0.0396),
            (2.2, [0.9742, 0.9771], 0.0842, [0.5553, 0.5729], [0.4269, 0.4524], 1.5588),
        ):
            with self.subTest(ru=ru):
                initial = [*START[:4], ru]
                result = circuit.solve_input(request(mode="replace", initial=initial))
                self.assertEqual(result["status"], "proposed")
                self.assertEqual(result["design"], ["TLV7041DBVR", *initial[1:]])
                self.assertEqual(result["work"]["used"], 2048 if ru else 1024)
                diag = result["diagnostics"]
                self.assertEqual(diag["predicted_pass"], ru == 10)
                data = diag["loads"][0]
                ratios = data["fractions"]
                for name, target in (("high", high), ("rise", rise), ("fall", fall)):
                    self.assertEqual([round(x, 4) for x in ratios[name]], target)
                self.assertEqual(round(ratios["low_max"], 4), low_max)
                self.assertEqual(round(data["sink_max_ma"], 4), sink)
                if ru == 10:
                    self.assertEqual([round(x, 4) for x in ratios["width"]], [0.1136, 0.1258])
                    self.assertTrue(data["steps_ok"])
                if ru == 2.2:
                    self.assertEqual(data["failed"], ["sink"])

    def test_nominal_feedback_with_no_pullup(self):
        c = circuit._corners(100, fitted=False, nominal=True)
        _, high, _, _ = circuit._nodes(tuple(START[1:]), c)
        self.assertAlmostEqual(float(high[0]), 0.34375, places=13)

    def test_step_history_holds_at_equality_and_rejects_unstable_transitions(self):
        v = np.ones(2)
        self.assertTrue(circuit._steps(v, np.array([0.55, 0.50]), np.array([0.45, 0.50])))
        self.assertFalse(circuit._steps(v, np.array([0.55, 0.80]), np.array([0.45, 0.50])))
        self.assertFalse(circuit._steps(v, np.array([0.55, 0.55]), np.array([0.45, 0.90])))


class Decisions(unittest.TestCase):
    def test_optimal_common_design_against_scalar_enumeration(self):
        cases = (
            (START, [[47, 0.5], [220, 0.5]]),
            (["TLV7031DBVR", 110, 120, 430, 4.7], [[68, 0.32], [150, 0.33]]),
        )
        for mode, (initial, loads) in product(("nominal", "joint"), cases):
            with self.subTest(mode=mode, initial=initial):
                q = request(mode, loads, initial)
                candidates = []
                for r in product(*circuit.CHOICES):
                    slack = scalar_score(r, loads, mode == "nominal")
                    if slack is not None:
                        edits = sum(a != b for a, b in zip(r, initial[1:], strict=True))
                        candidates.append((edits, -slack, r))
                edits, negative_score, expected = min(candidates)
                result = circuit.solve_input(q)
                self.assertEqual(result["status"], "proposed")
                self.assertEqual(result["design"], ["TLV7041DBVR", *expected])
                diag = result["diagnostics"]
                self.assertEqual(diag["changed_resistors"], edits)
                self.assertAlmostEqual(diag["worst_normalized_slack"], -negative_score, places=12)
                for data in diag["loads"]:
                    self.assertEqual(data["failed"], [])
                    self.assertEqual(data["corners"], 1 if mode == "nominal" else 2048)
                reverse = circuit.solve_input(request(mode, loads[::-1], initial))
                self.assertEqual(result["design"], reverse["design"])
                self.assertLess(len(json.dumps(result, allow_nan=False)), 8192)

    def test_pull_only_and_minimum_edits(self):
        q = request("pull")
        original = json.dumps(q)
        answer = circuit.solve_input(q)
        self.assertEqual(json.dumps(q), original)
        self.assertEqual(answer, circuit.solve_input(q))
        self.assertEqual(answer["design"][1:4], START[1:4])
        self.assertEqual(answer["work"]["candidates"], 15)
        self.assertEqual(answer["work"]["used"], 1024 + 14 * 2048)
        self.assertTrue(answer["diagnostics"]["predicted_pass"])
        initial = [*START[:4], 10]
        unchanged = circuit.solve_input(request(initial=initial, budget=2048))
        self.assertEqual(unchanged["design"][1:], initial[1:])
        self.assertEqual(unchanged["diagnostics"]["changed_resistors"], 0)
        self.assertEqual(unchanged["work"]["candidates"], 1)
        review = circuit.solve_input(request("pull", [[47, 0.5]]))
        self.assertEqual(review["status"], "review")
        self.assertIsNone(review["design"])

    def test_full_two_load_search_and_rejection(self):
        result = circuit.solve_input(request(loads=[[100, 0.5], [150, 0.0001]]))
        self.assertEqual(result["status"], "review")
        self.assertIsNone(result["design"])
        self.assertEqual(result["work"]["candidates"], 3000)
        self.assertEqual(result["work"]["used"], 11_878_400)
        self.assertEqual(result["diagnostics"]["rejected_by_gate"]["sink"], 3000)

    def test_budget_does_not_truncate_a_load_or_claim_a_partial_optimum(self):
        for budget, expected in ((0, 0), (2047, 0), (2048, 2048), (6143, 2048), (6144, 6144)):
            result = circuit.solve_input(request("pull", [[100, 0.5], [220, 0.5]], budget=budget))
            self.assertEqual(result["status"], "budget")
            self.assertIsNone(result["design"])
            self.assertEqual(result["work"]["used"], expected)
        incomplete = circuit.solve_input(request("pull", budget=29695))
        self.assertEqual(incomplete["status"], "budget")
        self.assertIsNone(incomplete["design"])
        self.assertEqual(circuit.solve_input(request("pull", budget=29696))["status"], "proposed")

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            circuit.solve_input({})
        for overrides in (
            {"mode": "other"},
            {"budget": True},
            {"budget": -1},
            {"budget": 12_288_001},
            {"extra": 0},
            {"loads": []},
            {"loads": [[47, 0.5]] * 3},
            {"loads": [[47.0, 0.5]]},
            {"loads": [[68, float("nan")]]},
            {"loads": [[68, float("inf")]]},
            {"loads": [[68, 0.0]]},
            {"loads": [[48, 0.5]]},
            {"loads": [(68, 0.5)]},
            {"initial": tuple(START)},
            {"initial": ["TLV7031S", *START[1:]]},
            {"initial": [*START[:4], False]},
            {"initial": [*START[:4], 1.2]},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                circuit.solve_input({**request(), **overrides})


if __name__ == "__main__":
    unittest.main()
