"""Synthetic electrical records. No simulator, CAD source or saved solution is needed."""

import copy
import json
import math
import unittest

from copperloop.multiplex import nodal, replay, screen, spice

STANDARD = ("balanced", ["isolated", 56, 120, 33, 150], 2)


def receipt(requests):
    # A truthful engine-unavailable receipt exercises the offline binder without
    # fabricating a native pass or invoking an external program.
    return spice._receipt(requests, spice._specs(requests), None, {}, {"engine": "ngspice_missing"})


def record(args=STANDARD):
    m = screen.assess(*args)
    q = nodal.spice_cases(*args)
    return m, q, receipt(q)


def selected(args, m):
    labels = {}
    for name, witness in m["endpoint"]["witnesses"].items():
        labels.setdefault(witness["corner"], []).append(name)
    return [r | dict(targets=labels[r["id"]]) for r in nodal.corners(*args) if r["id"] in labels]


def swap_bits(tag, mask):
    return f"c{int(tag[1:]) ^ mask:04d}"


class TestReplay(unittest.TestCase):
    def test_original_decisions_survive_json_and_unavailable_engine(self):
        for args, status in (
            (STANDARD, "certified"),
            ((*STANDARD[:2], 18.4), "unresolved"),
            ((*STANDARD[:2], 41), "failed"),
        ):
            m, q, r = record(args)
            before = json.dumps([m, q, r], sort_keys=True, allow_nan=False)
            self.assertEqual(m["status"], status)
            self.assertEqual(r["status"], "unresolved")
            self.assertTrue(replay.audit(*args, *json.loads(before)))
            self.assertEqual(before, json.dumps([m, q, r], sort_keys=True, allow_nan=False))

    def test_simulation_must_bind_the_original_request_before_numeric_comparison(self):
        m, q, r = record()
        q[0]["dc"]["01"][0] = math.nextafter(q[0]["dc"]["01"][0], math.inf)
        self.assertFalse(replay.audit(*STANDARD, m, q, r))
        self.assertTrue(replay.audit(*STANDARD, m, q, receipt(q)))
        q[0]["dc"]["01"][0] += 1e-11
        self.assertFalse(replay.audit(*STANDARD, m, q, receipt(q)))

    def test_real_solver_roundoff_does_not_allow_changed_response(self):
        m, q, _ = record()
        for change in ("voltage", "current", "tau", "dynamic", "physical", "name"):
            changed = copy.deepcopy(q)
            row = changed[0]
            if change == "voltage":
                row["dc"]["10"][2] += 1e-12
            elif change == "current":
                row["clamp"]["1"]["11"][2] += 1e-10
            elif change == "tau":
                row["tau_us"] += 1e-9
            elif change == "dynamic":
                row["settle"] += 1e-12
            elif change == "physical":
                for c in changed:
                    c["extra_pf"] = math.nextafter(c["extra_pf"], math.inf)
            else:
                changed[0]["targets"], changed[1]["targets"] = (
                    changed[1]["targets"],
                    changed[0]["targets"],
                )
            self.assertFalse(replay.audit(*STANDARD, m, changed, receipt(changed)), change)

    def test_genuine_equal_swing_and_tau_across_the_other_supply_rail(self):
        m, q, old = record()
        for name in ("high_11", "glitch", "settle", "fast"):
            w = m["endpoint"]["witnesses"][name]
            w["corner"] = swap_bits(w["corner"], 1)
        changed = selected(STANDARD, m)
        self.assertNotEqual(q, changed)
        self.assertFalse(replay.audit(*STANDARD, m, q, old))
        self.assertTrue(replay.audit(*STANDARD, m, changed, receipt(changed)))

    def test_wrong_tau_id_even_if_the_modified_summary_matches_the_new_request(self):
        m, _, _ = record()
        w = m["endpoint"]["witnesses"]["fast"]
        w["corner"] = swap_bits(w["corner"], 2)
        changed = selected(STANDARD, m)
        m["endpoint"]["tau_us"][0] = next(r["tau_us"] for r in changed if r["id"] == w["corner"])
        self.assertFalse(replay.audit(*STANDARD, m, changed, receipt(changed)))

    def test_false_dynamic_tie_cannot_redirect_to_another_capacitance(self):
        m, _, _ = record()
        w = m["endpoint"]["witnesses"]["glitch"]
        w["corner"] = swap_bits(w["corner"], 4)
        changed = selected(STANDARD, m)
        m["endpoint"]["metrics"]["glitch"] = next(
            r["glitch"] for r in changed if r["id"] == w["corner"]
        )
        self.assertFalse(replay.audit(*STANDARD, m, changed, receipt(changed)))

    def test_interchangeable_legacy_pin_extrema_really_must_be_symmetric(self):
        for second, expected in ((100, True), (120, False)):
            args = ("balanced", ["shunt", 100, second, 820, 150], 3)
            m, _, _ = record(args)
            w = m["endpoint"]["witnesses"]["legacy"]
            bits = f"{int(w['corner'][1:]):011b}"
            bits = "".join(bits[i] for i in (1, 0, 3, 2, 5, 4, 6, 7, 8, 9, 10))
            w["corner"] = f"c{int(bits, 2):04d}"
            w["state"] = w["state"][::-1]
            w["pin"] = "A" if w["pin"] == "B" else "B"
            q = selected(args, m)
            source = next(r for r in q if r["id"] == w["corner"])
            j = "AB".index(w["pin"])
            m["endpoint"]["metrics"]["legacy"] = abs(
                source["clamp"][w["rail"]][w["state"]][j] - source["baseline"][w["state"]][j]
            )
            self.assertEqual(replay.audit(*args, m, q, receipt(q)), expected)

    def test_provenance_and_input_identity(self):
        m, q, r = record()
        for args in (
            ("balanced", ["isolated", 56, 120, 39, 150], 2),
            ("balanced", STANDARD[1], 3),
            ("fault", STANDARD[1], 2),
        ):
            self.assertFalse(replay.audit(*args, m, q, r))
        self.assertFalse(replay.audit(*STANDARD, m, q, r | {"status": "confirmed"}))
        self.assertFalse(replay.audit(*STANDARD, m, q, r | {"absolute_tolerance": {}}))

    def test_never_relax_status_failure_lists_thresholds_or_original_observations(self):
        m, q, r = record()
        for path, value in [
            (["status"], "failed"),
            (["endpoint", "status"], "failed"),
            (["endpoint", "witnesses", "high_00", "state"], "11"),
            (["endpoint", "failures"], ["legacy"]),
            (["bounds", "failures"], ["fault"]),
            (["bounds", "extra_pf"], 3.0),
            (["bounds", "metrics", "span"], 0.0),
            (["bounds", "metrics", "settle"], 0.01),
            (["bounds", "thresholds", 0], math.nextafter(m["bounds"]["thresholds"][0], math.inf)),
            (
                ["endpoint", "thresholds", 0],
                math.nextafter(m["endpoint"]["thresholds"][0], math.inf),
            ),
            (
                ["endpoint", "metrics", "legacy"],
                math.nextafter(m["endpoint"]["metrics"]["legacy"], math.inf),
            ),
            (["endpoint", "metrics", "fault"], m["endpoint"]["metrics"]["fault"] + 1e-12),
            (["endpoint", "corner_count"], 2048.0),
        ]:
            saved = copy.deepcopy(m)
            at = saved
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = value
            self.assertFalse(replay.audit(*STANDARD, saved, q, r), path)

    def test_non_finite_input_and_incomplete_archives(self):
        m, q, r = record()
        for bad in (None, {}, [m], m | {"extra": True}):
            self.assertFalse(replay.audit(*STANDARD, bad, q, r))
        self.assertFalse(replay.audit(*STANDARD, m, [], r))
        self.assertFalse(replay.audit(*STANDARD, m, q, None))
        m["bounds"]["metrics"]["settle"] = float("nan")
        self.assertFalse(replay.audit(*STANDARD, m, q, r))


if __name__ == "__main__":
    unittest.main()
