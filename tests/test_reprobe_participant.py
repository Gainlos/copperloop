"""Run as a script to test the isolated package on synthetic inputs."""

import copy
import json
import unittest
from itertools import product
from unittest.mock import patch

import numpy as np

from copperloop.reprobe import participant


def _request(kind, mode):
    channels = (
        [dict(series_k=180, shunt_k=680), dict(series_k=180, shunt_k=680)]
        if kind == "cc"
        else [dict(series_k=220, shunt_k=470)]
    )
    return dict(
        kind=kind,
        mode=mode,
        channels=channels,
        active=len(channels) - 1,
        initial=dict(wait_ns=2000, window_ns=4000, gap_ns=3000, reads=1, ron_k=2, hold_pf=10),
        clocks=[[2000, 4000, 1], [5000, 6000, 1], [10000, 34000, 2], [100000, 150000, 2]],
        max_error=0.05,
        max_kick=0.002,
        budget=10000000,
    )


def _reference(kind, pair, schedule):
    """Separate scalar calculation using DC nodal solves and symmetric eigendecomposition."""
    if kind == "cc":
        line, drivers, loads, pads = 5.1, [10, 22, 56], [2000, 10000], [10, 50]
    else:
        line, drivers, loads, pads = 10, [0.02, 0.08], [1000, 4700], [10, 40]
    corners = product([0.95, 1.05], [0.99, 1.01], [0.99, 1.01], drivers, loads, [10, 50], pads)
    error = kick = 0.0
    for tl, ts, tp, drive, load, cl, cp in corners:
        gl = 1 / (line * tl)
        gs = 1 / (pair["series_k"] * ts)
        gp = 1 / (pair["shunt_k"] * tp) + 1 / load
        dc, networks = [], []
        for high in (False, True):
            gd = 1 / drive if high == (kind == "cc") else 0
            g = np.array([[gl + gs + gd, -gs], [-gs, gs + gp]])
            dc.append(np.linalg.solve(g, [gd if kind == "cc" else gl, 0]))
            networks.append(g)
        dl, dp = dc[1] - dc[0]
        for after in (0, 1):
            target = np.array([*dc[after], dc[after][1]])
            free = np.zeros((3, 3))
            free[:2, :2] = networks[after]
            tracked = free.copy()
            tracked[1:, 1:] += np.array([[1, -1], [-1, 1]]) / schedule["ron_k"]
            scale = np.sqrt([cl, cp, schedule["hold_pf"]])

            def advance(v, g, t, scale=scale, target=target):
                rates, u = np.linalg.eigh(g / np.outer(scale, scale))
                coeff = u.T @ (scale * (v - target))
                return target + u @ (np.exp(-rates * t) * coeff) / scale

            for pre in (0, 1):
                v = np.array([*dc[1 - after], pre])
                for index in range(schedule["reads"]):
                    v = advance(v, free, schedule["wait_ns" if index == 0 else "gap_ns"])
                    v = advance(v, tracked, schedule["window_ns"])
                    kick = max(kick, abs(v[0] - target[0]) / dl)
                error = max(error, abs(v[2] - target[1]) / dp)
    return error, kick


class ParticipantTests(unittest.TestCase):
    def test_dynamic_extrema_against_scalar_reference(self):
        for kind, reads in product(("pull", "cc"), (1, 2)):
            with self.subTest(kind=kind, reads=reads):
                data = _request(kind, "keep")
                data["initial"].update(reads=reads, ron_k=9, hold_pf=37, gap_ns=12000)
                data["clocks"][0][2] = reads
                result = participant.solve_input(data)
                diag = result["diagnostics"]
                reference = _reference(kind, data["channels"][data["active"]], data["initial"])
                np.testing.assert_allclose(
                    [diag["max_error"], diag["max_kick"]], reference, rtol=1e-9, atol=1e-10
                )
                self.assertLess(diag["slack"], 0)
                self.assertEqual(result["status"], "proposed")
                self.assertEqual(result["schedule"], data["initial"])
                self.assertEqual(result["channels"], data["channels"])
                count = 512 if kind == "pull" else 768
                self.assertEqual(result["work"]["trials"], count)
                self.assertEqual(result["work"]["used"], 1 + count)

    def test_clock_change_and_no_mutation(self):
        for kind in ("cc", "pull"):
            data = _request(kind, "timing")
            before = copy.deepcopy(data)
            result = participant.solve_input(data)
            self.assertEqual(result["status"], "proposed")
            self.assertEqual(result["channels"], data["channels"])
            self.assertEqual(
                result["schedule"],
                data["initial"] | dict(wait_ns=100000, window_ns=150000, reads=2),
            )
            self.assertEqual(result["work"]["screens"], 1)
            self.assertGreater(result["diagnostics"]["slack"], 0)
            self.assertEqual(data, before)
            data["clocks"].reverse()
            self.assertEqual(participant.solve_input(data), result)
            self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_old_spread_gate_and_one_edit_repair(self):
        for active in (0, 1):
            data = _request("cc", "timing")
            data["active"] = active
            data["channels"][1 - active]["shunt_k"] = 470
            data["channels"][active]["shunt_k"] = 1000
            data["initial"].update(wait_ns=100000, window_ns=150000, reads=2)
            result = participant.solve_input(data)
            self.assertEqual(result["status"], "review")
            self.assertEqual(result["work"]["trials"], 0)
            self.assertIsNone(result["channels"])
            self.assertIsNone(result["schedule"])
            data["mode"] = "keep"
            result = participant.solve_input(data)
            self.assertEqual(result["status"], "proposed")
            self.assertEqual(result["diagnostics"]["old"], "failed")
            data["mode"] = "resistors"
            result = participant.solve_input(data)
            self.assertEqual(result["status"], "proposed")
            self.assertEqual(result["schedule"], data["initial"])
            self.assertEqual(result["channels"][1 - active], data["channels"][1 - active])
            changed = result["channels"][active]
            self.assertEqual(sum(v != changed[k] for k, v in data["channels"][active].items()), 1)
            self.assertEqual(result["diagnostics"]["old"], "passed")

    def test_joint_and_review(self):
        data = _request("pull", "joint")
        data["channels"][0] = dict(series_k=100, shunt_k=100)
        result = participant.solve_input(data)
        self.assertEqual(result["status"], "proposed")
        self.assertNotEqual(result["schedule"], data["initial"])
        self.assertTrue(all(v != 100 for v in result["channels"][0].values()))
        data["mode"] = "resistors"
        result = participant.solve_input(data)
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["work"]["screens"], len(participant.electrical.GRID) ** 2)
        self.assertEqual(
            result["work"]["used"], result["work"]["screens"] + result["work"]["trials"]
        )

    def test_precedence_and_ties(self):
        data = _request("pull", "joint")

        # Smaller nominal error can give worse normalized kick. The remaining
        # exact tie should prefer the smaller clock tuple in either input order.
        def scores(kind, design, schedule):
            return {
                2000: (0.051, 0),
                5000: (0.010, 0.0019),
                10000: (0.025, 0.0001),
                100000: (0.025, 0.0001),
            }[schedule["wait_ns"]]

        with patch.object(participant, "_predict", scores):
            result = participant.solve_input(data)
            self.assertEqual(result["schedule"]["wait_ns"], 10000)
            self.assertEqual(result["work"]["screens"], 1)
            self.assertEqual(result["diagnostics"]["slack"], 0.5)
            data["initial"].update(wait_ns=5000, window_ns=6000)
            result = participant.solve_input(data)
            self.assertEqual(result["schedule"], data["initial"])
            self.assertEqual(result["work"]["trials"], 512)

    def test_budget_and_unresolved(self):
        data = _request("pull", "timing")
        for budget, used in ((0, 0), (512, 1), (513, 513), (2048, 1537)):
            result = participant.solve_input(data | dict(budget=budget))
            self.assertEqual(result["status"], "budget")
            self.assertEqual(result["work"]["used"], used)
            self.assertIsNone(result["channels"])
            self.assertIsNone(result["schedule"])
        with patch.object(
            participant.electrical, "evaluate", return_value=dict(status="unresolved")
        ):
            self.assertEqual(participant.solve_input(data)["status"], "review")

    def test_invalid_fields(self):
        for path, value in (
            (["active"], True),
            (["active"], 1),
            (["mode"], "extra"),
            (["initial", "reads"], True),
            (["initial", "wait_ns"], 1001),
            (["initial", "hold_pf"], 101),
            (["clocks", 2, 1], 200001),
            (["channels", 0, "series_k"], 220.0),
            (["channels", 0, "shunt_k"], 101),
            (["budget"], True),
            (["max_error"], float("nan")),
            (["max_kick"], False),
            (["misc"], 0),
        ):
            data = _request("pull", "joint")
            node = data
            for field in path[:-1]:
                node = node[field]
            node[path[-1]] = value
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                participant.solve_input(data)


if __name__ == "__main__":
    unittest.main()
