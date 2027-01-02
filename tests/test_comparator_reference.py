"""Replay counts from independent fixture selections and check set intersections."""

import json
import unittest

from copperloop.comparator import reference as study


class StudyTest(unittest.TestCase):
    def test_discrete_census(self):
        report = study.study(raw=True)
        rows = report.pop("rows")
        self.assertEqual(report["candidate_recipes"], 3000)
        self.assertEqual(report["recipe_load_pairs"], 15000)
        self.assertEqual(len(rows), 15000)
        self.assertEqual(sum(row["count"] for row in rows), 29696000)
        examples = [v["status"] for v in report["controls"]]
        self.assertEqual(examples, ["pass", "failed", "pass", "failed", "failed"])
        json.dumps(report, allow_nan=False)
        cases = report["orders"]
        self.assertEqual(
            [(r["passed"], r["minimal_resistor_edits"]) for r in cases.values()],
            [
                (94, 1),
                (52, 2),
                (10, 3),
                (0, None),
                (3, 3),
                (1, 3),
                (0, None),
                (8, 3),
                (20, 2),
                (1, 3),
            ],
        )
        for k, r in cases.items():
            with self.subTest(name=k):
                selections = []
                for spec in r["fixtures"]:
                    choices = {
                        tuple(line["parts_k"])
                        for line in rows
                        if line["load_k"] == spec["load_k"]
                        and not line["failed_except_sink"]
                        and line["bounds"]["sink_ma"][1] <= spec["current_limit_ma"]
                    }
                    self.assertEqual(len(choices), spec["individual_passes"])
                    selections.append(choices)
                common = set.intersection(*selections)
                self.assertEqual(len(common), r["passed"])
                self.assertEqual(sum(r["by_resistor_edits"]), r["passed"])
                self.assertEqual(sum(r["by_changed_components"].values()), r["passed"])
                if common:
                    chosen = r["sample_minimal_edit_design"]
                    self.assertIn(tuple(chosen[1:]), common)
                    self.assertEqual(
                        sum(p != q for p, q in zip(chosen[1:], study.BASE, strict=True)),
                        r["minimal_resistor_edits"],
                    )
                else:
                    self.assertIsNone(r["sample_minimal_edit_design"])
                    self.assertGreater(r["minimal_worst_sink_excess_ma"], 0)
        conflict = cases["shared_conflict"]["fixtures"]
        self.assertEqual([f["possible_ru_k"] for f in conflict], [[15, 18], [33, 47, 68]])
        for load in report["loads"]:
            counts = [v["passed"] for v in load["current_sweep"]]
            self.assertEqual(counts, sorted(counts))


if __name__ == "__main__":
    unittest.main()
