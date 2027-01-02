"""Self-contained synthetic tests for the standalone participant."""

import ast
import copy
import json
import math
import unittest
from itertools import product
from pathlib import Path

import numpy as np

from copperloop.multiplex import planner
from copperloop.multiplex.request import spec


def independent_estimate(request, shape, trio, cap, extra):
    """Solve small KCL systems without the planner's branch-current reduction."""
    f = request["fixture"]
    axes = (
        f["driver"],
        f["driver"],
        f["legacy_k"],
        f["legacy_k"],
        request["res_scale"],
        request["res_scale"],
        request["res_scale"],
        f["adc_k"],
    )
    voltages = []
    fault = shift = pulse = residual = 0.0
    for da, db, la, lb, ka, kb, kx, adc in product(*axes):
        n = 3 if shape == "shunt" else 4
        p = n - 1
        g = np.zeros((n, n))

        def stamp(a, b, r, g=g):
            g[a, a] += 1 / r
            if b is not None:
                g[b, b] += 1 / r
                g[a, b] -= 1 / r
                g[b, a] -= 1 / r

        stamp(0, None, da)
        stamp(1, None, db)
        stamp(0, None, la)
        stamp(1, None, lb)
        stamp(0, 2, trio[0] * ka)
        stamp(1, 2, trio[1] * kb)
        stamp(2, None if n == 3 else 3, trio[2] * kx)
        input_i = np.zeros((n, 4))
        input_i[:2, :] = np.array([[0, 0, 1, 1], [0, 1, 0, 1]]) / np.array([[da], [db]])
        old = np.linalg.solve(np.diag([1 / da + 1 / la, 1 / db + 1 / lb]), input_i[:2, :])
        for voltage in (0, 1):
            clip = g.copy()
            clip[p, :] = 0
            clip[p, p] = 1
            drive = input_i.copy()
            drive[p] = voltage
            solved = np.linalg.solve(clip, drive)
            shift = max(shift, float(abs(solved[:2] - old).max()))
            fault = max(fault, float(abs(g[p] @ solved).max()) * 1000 * max(request["supply_v"]))
        stamp(p, None, adc)
        voltage = np.linalg.solve(g, input_i)[p, :]
        voltages.append(voltage)
        test = np.zeros(n)
        test[p] = 1
        z = np.linalg.solve(g, test)[p]
        swing = max(voltage) - min(voltage)
        minimum = (cap * min(request["cap_scale"]) + min(f["adc_pf"]) + extra) * z / 1000
        maximum = (cap * max(request["cap_scale"]) + max(f["adc_pf"]) + extra) * z / 1000
        pulse = max(pulse, swing * (1 - math.exp(-f["pulse_us"] / minimum)))
        residual = max(residual, swing * math.exp(-f["sample_us"] / maximum))
    lo, hi = np.min(voltages, axis=0), np.max(voltages, axis=0)
    gap = min(lo[1:] - hi[:-1]) - 2 * (f["residual"] + f["adc_error"])
    return [
        lo[-1] / f["min_high"] - 1,
        (1 - hi[-1]) / (1 - f["max_high"]) - 1,
        gap / f["decoded_gap"] - 1,
        1 - fault / f["fault_ua"],
        1 - shift / f["legacy_shift"],
        1 - pulse / f["max_excursion"],
        1 - residual / f["residual"],
    ], (lo[1:] + hi[:-1]) / 2


class TestPlanner(unittest.TestCase):
    def test_no_project_imports(self):
        tree = ast.parse(Path(planner.__file__).read_text())
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            if isinstance(node, ast.ImportFrom):
                imports.add(node.module)
        self.assertLessEqual(
            imports, {"__future__", "json", "math", "sys", "itertools", "statistics", "numpy"}
        )

    def test_numerical_estimate_agrees_with_direct_kcl_on_custom_parts(self):
        request = spec()
        request["fixture"].update(driver=[0.14, 0.39], legacy_k=[70, 108], adc_k=[1050, 3500])
        trio = (115, 213, 348)
        for shape in ("shunt", "isolated"):
            margin, cuts, z, amp = planner._port(
                request, shape, np.array([trio]), planner._endpoints(request, False)
            )
            dynamic = planner._dynamic(request, np.array([2.5, 28.5]), 191, z[0], amp[0])
            for i, extra in enumerate([2.5, 28.5]):
                expected, thresholds = independent_estimate(request, shape, trio, 191, extra)
                np.testing.assert_allclose(
                    np.r_[margin[0], dynamic[i]], expected, atol=1e-11, rtol=0
                )
                np.testing.assert_allclose(cuts[0], thresholds, atol=1e-12, rtol=0)

    def test_single_assembly_modes_keep_infeasibility_distinct(self):
        for profile, mode in product(("balanced", "headroom", "fault", "conflict"), planner.MODES):
            request = spec(profile, mode)
            before = copy.deepcopy(request)
            plan = planner.plan(request)
            self.assertEqual(before, request)
            self.assertEqual(json.loads(json.dumps(plan, allow_nan=False)), plan)
            self.assertEqual(plan["work"]["complete"], True)
            self.assertLessEqual(plan["work"]["used"], request["budget"])
            if profile == "conflict":
                self.assertEqual(plan["status"], "no_candidate")
                self.assertEqual(plan["reason"], "no_static_candidate")
                self.assertIsNone(plan["design"])
                continue
            self.assertEqual(plan["status"], "proposed")
            self.assertEqual(plan["cost"], plan["positions"]["A"])
            self.assertEqual(plan["thresholds"], sorted(plan["thresholds"]))
            self.assertTrue(plan["estimate"]["predicted_pass"])
            if plan["lock"]:
                self.assertEqual(plan["lock"]["design"], plan["design"])
                self.assertEqual(plan["lock"]["thresholds"], plan["thresholds"])

    def test_shared_bom_prediction_and_failure_retention(self):
        f, m, j = (planner.plan(spec(mode=mode, pair=True)) for mode in planner.MODES)
        self.assertEqual(f["estimate"]["sites"]["A"]["failed"], [])
        self.assertEqual(f["estimate"]["sites"]["B"]["failed"], ["settle"])
        self.assertFalse(f["estimate"]["predicted_pass"])
        self.assertTrue(f["lock"]["predicted_pass"])
        self.assertEqual(m["lock"]["sites"]["B"]["extra_pf"], 45.5)
        self.assertFalse(m["lock"]["predicted_pass"])
        self.assertTrue(m["estimate"]["predicted_pass"])
        self.assertTrue(j["estimate"]["predicted_pass"])
        self.assertGreater(j["estimate"]["min_slack"], m["estimate"]["min_slack"])
        self.assertLess(j["cost"], m["cost"])
        self.assertIsNone(j["lock"])
        self.assertEqual(j["work"]["placements"], 100 * j["work"]["recipes"])
        self.assertEqual(f["work"]["placements"], 100)
        self.assertEqual(m["work"]["placements"], 100)
        self.assertEqual(m["work"]["estimates"], m["work"]["recipes"])

    def test_catalog_and_site_permutations_and_ignored_profile_names(self):
        s = spec(pair=True)
        before = planner.plan(s)
        for name in ("resistors_k", "capacitors_pf", "shapes"):
            s[name].reverse()
        s["sites"] = {
            name: list(reversed(options)) for name, options in reversed(s["sites"].items())
        }
        s["fixture"]["name"] = "ignore-these-arbitrary-words"
        self.assertEqual(planner.plan(s), before)
        del s["fixture"]["name"]
        self.assertEqual(planner.plan(s), before)

    def test_tie_break_and_site_cost_do_not_assume_id_equals_load(self):
        s = spec(mode="middle")
        s["sites"] = {"A": [[91, 2.75], [3, 2.75], [4, 2.75]]}
        r = planner.plan(s)
        self.assertEqual(r["positions"], {"A": 3})
        self.assertEqual(r["estimate"]["sites"]["A"]["extra_pf"], 2.75)
        self.assertEqual(r["cost"], 3)

    def test_no_alternative_sites_preserves_predicted_failure(self):
        s = spec(pair=True)
        s["sites"] = {"A": [[4, 1]], "B": [[7, 41]]}
        r = planner.plan(s)
        self.assertEqual(r["positions"], {"A": 4, "B": 7})
        self.assertEqual(r["cost"], 11)
        self.assertFalse(r["estimate"]["predicted_pass"])
        self.assertTrue(any(row["failed"] for row in r["estimate"]["sites"].values()))

    def test_every_booking_phase_obeys_exact_budget(self):
        request = spec(mode="middle", pair=True)
        full = planner.plan(request)
        used = 0
        for stage in ("midpoint", "corners", "estimates", "placements"):
            amount = full["work"][stage]
            small = request | {"budget": used + amount - 1}
            stopped = planner.plan(small)
            self.assertEqual(stopped["status"], "budget_exhausted")
            self.assertIsNone(stopped["design"])
            self.assertFalse(stopped["work"]["complete"])
            self.assertEqual(stopped["work"]["blocked"], stage)
            self.assertEqual(stopped["work"]["used"], used)
            self.assertEqual(stopped["work"]["required_next"], amount)
            used += amount
        self.assertEqual(used, full["work"]["used"])
        self.assertEqual(planner.plan(request | {"budget": used})["design"], full["design"])

    def test_catalog_and_shape_are_taken_from_inputs(self):
        s = spec()
        s.update(shapes=["shunt"], capacitors_pf=[165], resistors_k=[110, 235, 1910])
        p = planner.plan(s)
        self.assertEqual(p["design"][0], "shunt")
        self.assertEqual(p["design"][-1], 165)
        self.assertLessEqual(set(p["design"][1:4]), set(s["resistors_k"]))
        self.assertEqual(p["work"]["midpoint"], 3**3)

    def test_invalid_inputs(self):
        s = spec()
        for change in (
            {"budget": True},
            {"budget": -1},
            {"mode": "other"},
            {"shapes": []},
            {"shapes": ["shunt", "shunt"]},
            {"sites": {"B": [[1, 1]]}},
            {"sites": {"A": [[1, float("nan")]]}},
            {"sites": {"A": [[1, 1], [1, 2]]}},
            {"sites": {"A": [[True, 0]]}},
            {"sites": {"A": [[1, -1]]}},
            {"supply_v": [2, 1]},
            {"cap_scale": [1, float("inf")]},
            {"resistors_k": [1, 1]},
            {"capacitors_pf": [False]},
            {"answers": [1]},
            {"fixture": {}},
            {"fixture": s["fixture"] | {"max_high": 1}},
            {"fixture": s["fixture"] | {"extra": "ignored"}},
        ):
            with self.assertRaises(ValueError):
                planner.plan(s | change)
        with self.assertRaises(ValueError):
            planner._unique([("a", 1), ("a", 2)])


if __name__ == "__main__":
    unittest.main()
