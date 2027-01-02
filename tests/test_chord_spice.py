"""Host-side replay and parser tests plus optional local ngspice 44.2 controls."""

import copy
import io
import itertools
import json
import shutil
import unittest
from unittest.mock import patch

from copperloop.chord import spice

SLOTS = list(range(9))
ACTIONS = (
    [()]
    + [(k,) for k in SLOTS]
    + list(itertools.combinations(SLOTS, 2))
    + [(0, 1, k) for k in range(2, 9)]
)


class OfflineTests(unittest.TestCase):
    def test_invalid_inputs_cannot_produce_decks(self):
        with patch.object(spice, "_run", side_effect=AssertionError("unexpected execution")):
            for slots, diodes, actions in (
                (list(range(8)), [0] * 9, [()]),
                ([1] * 9, [0] * 9, [()]),
                ([False, *SLOTS[1:]], [0] * 9, [()]),
                (SLOTS, [0] * 8, [()]),
                (SLOTS, [0] * 8 + [2], [()]),
                (SLOTS, [True] * 9, [()]),
                (SLOTS, [0] * 9, []),
                (SLOTS, [0] * 9, [(9,)]),
                (SLOTS, [0] * 9, [(True,)]),
                (SLOTS, [0] * 9, [(1, 1)]),
                (SLOTS, [0] * 9, [(1, 2), (2, 1)]),
                (SLOTS, [0] * 9, [(1, 2, 3, 4)]),
                (SLOTS, [0] * 9, [["bad"]]),
                (SLOTS, [0] * 9, ACTIONS + [(2, 3, 4)]),
            ):
                with (
                    self.subTest(slots=slots, diodes=diodes, actions=actions),
                    self.assertRaises(ValueError),
                ):
                    spice.measure(slots, diodes, actions)

    def test_single_file_transient_layout(self):
        deck = spice._deck(SLOTS, [1, -1] + [0] * 7, [(), (0, 1)], "fast", 200).decode()
        self.assertIn("Dk9 c3 d9 keydiode", deck)
        self.assertIn("Dk10 d10 c4 keydiode", deck)
        self.assertNotIn("Dk0 ", deck)
        self.assertIn("Sd5 r5 0 g2 0 pullsw", deck)
        self.assertIn("tran 200n 30u 0 200n", deck)
        self.assertEqual(deck.count("wrdata "), 1)
        self.assertNotIn(".include", deck.lower())

    def test_parser_reorders_cases_only_not_within_rows(self):
        good = (
            "time c0 c1 c2 c3 c4 c5\n"
            "0 0 0 0 0 0 0\n"
            "9e-6 1 2 3 4 5 6\n"
            "19e-6 7 8 9 10 11 12\n"
            "29e-6 13 14 15 16 17 18\n"
            "30e-6 0 0 0 0 0 0\n"
        )
        self.assertEqual(
            spice._parse(io.StringIO(good), 2),
            [[1, 2, 3, 7, 8, 9, 13, 14, 15], [4, 5, 6, 10, 11, 12, 16, 17, 18]],
        )
        for broken in (
            good.replace("c0 c1", "c1 c0"),
            good.replace("19e-6", "18e-6"),
            good.replace("19e-6", "9e-6"),
            good.replace("30e-6", "29.99e-6"),
            good.replace("13 14", "13"),
            good.replace("13 14", "nan 14"),
            good.replace("0 0 0 0 0 0 0", ""),
            good.replace("0 0 0 0 0 0 0", "1e-6 0 0 0 0 0 0"),
        ):
            with self.assertRaises(ValueError):
                spice._parse(io.StringIO(broken), 2)

    def test_thresholds_and_disagreement_are_explicit(self):
        a = [0.99, 2.31, 1.7, 0.9899, 2.3099, 0.01, 3.3, 0.0, 1.01]
        b = [0.99, 2.31, 1.7, 0.9901, 2.3101, 0.02, 3.3, 0.0, 1.01]
        case = spice._pattern((), a, b)
        self.assertEqual(case["bits"], "01????10?")
        self.assertEqual(case["delta_v"][5], 0.01)
        self.assertLess(case["margin_v"][2], 0)
        self.assertLess(case["margin_v"][4], 0)

    def test_replay_rebuilds_fields_and_input_fingerprints(self):
        args = (SLOTS, [1] * 9, [(), (0,)])
        with patch.object(
            spice, "_run", side_effect=lambda *a: [[3.25] * 9, [0.6] + [3.25] * 8]
        ) as run:
            result = spice.measure(*args)
            self.assertEqual(run.call_count, 4)
        with patch.object(spice, "_run", side_effect=AssertionError("replay must be offline")):
            self.assertTrue(spice.audit(*args, json.loads(json.dumps(result))))
            for altered in (
                (SLOTS[::-1], args[1], args[2]),
                (SLOTS, [0] * 9, args[2]),
                (SLOTS, args[1], args[2][::-1]),
            ):
                with self.assertRaises(ValueError):
                    spice.audit(*altered, result)
            for path, bad in (
                (("version",), "wrong"),
                (("converged",), 1),
                (("uncertain",), False),
                (("inputs_sha256",), "x"),
                (("model", "sample_us", 1), 17),
                (("runs", 0, "stimulus", 0), "x"),
                (("runs", 1, "corner"), "fast"),
                (("runs", 1, "patterns", 1, "action"), [1]),
                (("runs", 0, "patterns", 0, "bits"), "000000000"),
                (("runs", 0, "patterns", 1, "volts", 0), 0.5),
                (("runs", 0, "patterns", 1, "coarse_v", 0), 0.7),
                (("runs", 0, "patterns", 1, "delta_v", 0), 0.1),
                (("runs", 1, "patterns", 0, "margin_v", 3), 1.0),
                (("runs", 1, "patterns", 0, "volts", 1), float("nan")),
                (("runs", 1, "patterns"), []),
                (("extra",), 1),
            ):
                changed = copy.deepcopy(result)
                node = changed
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = bad
                with self.assertRaises(ValueError):
                    spice.audit(*args, changed)

    def test_nonconverged_record_is_preserved_and_rejected(self):
        args = (SLOTS, [0] * 9, [()])
        with patch.object(spice, "_run", side_effect=[[[3.2] * 9], [[3.3] * 9]] * 2):
            result = spice.measure(*args)
        self.assertFalse(result["converged"])
        self.assertEqual(result["uncertain"], 18)
        with self.assertRaisesRegex(ValueError, "step_disagreement"):
            spice.audit(*args, result)


@unittest.skipUnless(shutil.which("ngspice"), "needs ngspice 44.2")
class NativeTests(unittest.TestCase):
    def check_scan(self, slots, diodes, actions):
        result = spice.measure(slots, diodes, actions)
        self.assertTrue(spice.audit(slots, diodes, actions, result))
        self.assertEqual([r["corner"] for r in result["runs"]], ["fast", "slow"])
        self.assertEqual(len({h for r in result["runs"] for h in r["stimulus"]}), 4)
        self.assertLessEqual(result["max_delta_v"], 0.0005)
        for run in result["runs"]:
            self.assertEqual([p["action"] for p in run["patterns"]], list(map(list, actions)))
        return result

    def test_53_isolated_contacts_and_a_ghost(self):
        self.assertEqual(len(ACTIONS), 53)
        clear = self.check_scan(SLOTS, [1] * 9, ACTIONS)
        bridge = self.check_scan(SLOTS, [0] * 9, ACTIONS)
        for run in clear["runs"]:
            for pattern in run["patterns"]:
                # This oracle is used only in the positive control, never by the solver.
                zeros = {i for i, ch in enumerate(pattern["bits"]) if ch == "0"}
                self.assertEqual(zeros, set(pattern["action"]))
                self.assertNotIn("?", pattern["bits"])
        for run in bridge["runs"]:
            ghost = run["patterns"][ACTIONS.index((0, 1, 3))]
            self.assertEqual(ghost["bits"], "001001111")
            self.assertLess(ghost["volts"][4], 0.99)

    def test_non_identity_slots_and_reversed_orientation(self):
        result = self.check_scan(SLOTS[::-1], [1, -1] + [0] * 7, [(), (0,), (1,)])
        for run in result["runs"]:
            self.assertEqual(
                [p["bits"] for p in run["patterns"]], ["111111111", "111111110", "111111111"]
            )

    def test_three_forward_drops_give_an_ambiguous_column(self):
        result = self.check_scan(SLOTS, [-1, 1, 0, 1] + [0] * 5, [(0, 1, 3)])
        self.assertEqual(result["uncertain"], 2)
        for run in result["runs"]:
            event = run["patterns"][0]
            self.assertEqual(event["bits"], "1010?1111")
            self.assertTrue(0.99 < event["volts"][4] < 2.31)
            self.assertLess(event["margin_v"][4], 0)


if __name__ == "__main__":
    unittest.main()
