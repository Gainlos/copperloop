"""Offline controls. Set ATLAS_EXHAUSTIVE=1 for the slower one-load-at-a-time replay."""

import json
import math
import os
import unittest
from unittest.mock import patch

from copperloop.multiplex import atlas, limits, screen


class AtlasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = atlas.report()
        cls.internal = atlas.report(include_witness=True)

    def test_json_and_redaction(self):
        with self.assertRaises(ValueError):
            atlas.report(include_witness="false")
        encoded = json.dumps(self.public, sort_keys=True, allow_nan=False)
        self.assertNotIn('"design"', encoded)
        self.assertNotIn('"thresholds"', encoded)
        trim = json.loads(json.dumps(self.internal, allow_nan=False))
        self.assertTrue(trim["methods"]["included_best_witnesses"])
        trim["methods"]["included_best_witnesses"] = False
        for case in trim["scenarios"].values():
            if case["best"]:
                del case["best"]["design"], case["best"]["thresholds"]
        self.assertEqual(trim, self.public)

    def test_grid(self):
        scenarios = self.public["scenarios"]
        self.assertEqual(self.public["population"], 2 * 29**3 * 5)
        controls = {
            "balanced": ([21, 20, 21, 21, 23, 24, 24, 23, 24, 24], 27, 1, 3),
            "headroom": ([29, 32, 33, 31, 31, 30, 29, 29, 27, 28], 36, 1, 36),
            "fault": ([2] * 10, 2, 0, 0),
            "conflict": ([0] * 10, 0, 0, 0),
        }
        self.assertEqual(set(scenarios), {*controls, "shared"})
        for name, (counts, unique, pending, shunt) in controls.items():
            with self.subTest(name=name):
                row = scenarios[name]
                cells = row["cells"]
                self.assertEqual([cell["certified"] for cell in cells], counts)
                self.assertEqual([cell["unresolved"] for cell in cells], [0, pending] + [0] * 8)
                self.assertEqual(row["unique"]["certified"], unique)
                self.assertEqual(row["unique"]["both"], pending)
                self.assertEqual(row["unique"]["unresolved"], 0)
                self.assertEqual(row["by_shape"]["shunt"]["unique"]["certified"], shunt)
        self.assertIsNone(scenarios["conflict"]["best"])
        self.assertEqual(scenarios["conflict"]["frontier"], [])

    def test_partition_and_loads(self):
        for name, row in self.public["scenarios"].items():
            two = name == "shared"
            self.assertEqual(len(row["cells"]), 100 if two else 10)
            for cell in row["cells"]:
                self.assertEqual(cell["total"], 243890)
                p = cell["positions"]
                self.assertEqual(cell["cost"], sum(p.values()))
                self.assertEqual(cell["extra_pf"]["A"], p["A"])
                if two:
                    self.assertEqual(cell["extra_pf"]["B"], 40 + p["B"])
                for key in ("certified", "unresolved", "total", "failed"):
                    self.assertEqual(
                        cell[key], sum(part[key] for part in cell["by_shape"].values())
                    )
                    self.assertEqual(row["combinations"][key], sum(c[key] for c in row["cells"]))
                self.assertEqual(cell["best_min_slack"] is not None, bool(cell["certified"]))
            for summary in (row, *row["by_shape"].values()):
                for key in ("combinations", "unique"):
                    s = summary[key]
                    self.assertEqual(s["total"], s["certified"] + s["unresolved"] + s["failed"])
                u = summary["unique"]
                self.assertEqual(u["ever_unresolved"], u["both"] + u["unresolved"])
                for left, right in zip(summary["frontier"], summary["frontier"][1:], strict=False):
                    self.assertLess(left["cost"], right["cost"])
                    self.assertLess(left["min_slack"], right["min_slack"])

    def test_shared(self):
        row = self.public["scenarios"]["shared"]
        self.assertEqual(row["combinations"]["total"], 24_389_000)
        self.assertEqual(row["sites_with_certificate"], 19)
        self.assertEqual(row["combinations"]["certified"], 28)
        self.assertEqual(row["combinations"]["unresolved"], 0)
        self.assertEqual(row["unique"]["certified"], 3)
        self.assertEqual(row["by_shape"]["isolated"]["unique"]["certified"], 3)
        self.assertEqual(
            [(p["cost"], p["positions"]) for p in row["frontier"]],
            [(i + 1, {"A": i, "B": 1}) for i in range(6, 9)],
        )
        self.assertAlmostEqual(row["best"]["min_slack"], 0.013768438608, places=11)

    def test_certificate_and_best(self):
        for row in self.internal["scenarios"].values():
            best = row["best"]
            if best is None:
                continue
            case = limits.fixture(row["profile"])
            loads = next(c["extra_pf"] for c in row["cells"] if c["positions"] == best["positions"])
            margins = []
            for load in loads.values():
                m = screen.assess(case, best["design"], load)
                self.assertEqual(m["status"], "certified")
                margins.append(m["bounds"]["min_slack"])
                self.assertEqual(
                    best["thresholds"], [round(x, 12) for x in m["bounds"]["thresholds"]]
                )
            self.assertEqual(best["min_slack"], round(min(margins), 12))
            self.assertEqual(
                best["min_slack"], max(c["best_min_slack"] for c in row["cells"] if c["certified"])
            )

    def test_numerical_guard(self):
        case = limits.BALANCED
        best = self.internal["scenarios"]["balanced"]["best"]
        sample, load = best["design"], best["positions"]["A"]
        r = screen.assess(case, sample, load)
        self.assertEqual(r["status"], "certified")
        with patch.object(screen, "assess", return_value=r):
            r["bounds"]["min_slack"] = 1e-14
            self.assertEqual(atlas._measurement(case, sample, load), (set(), None))
            r["bounds"]["min_slack"] = 0.1
            r["bounds"]["thresholds"][0] = 0.0
            self.assertEqual(atlas._measurement(case, sample, load), (set(), None))
            r["endpoint"]["metrics"]["span"] = math.nan
            with self.assertRaisesRegex(ArithmeticError, "nonfinite"):
                atlas._measurement(case, sample, load)
            r["endpoint"]["metrics"]["span"] = case.min_high * (1 - 1e-14)
            r["endpoint"]["failures"] = ["span"]
            r["status"] = "failed"
            self.assertEqual(atlas._measurement(case, sample, load), (set(), None))
            r["endpoint"]["metrics"]["span"] = case.min_high * (1 - 1e-9)
            self.assertEqual(atlas._measurement(case, sample, load), ({"span"}, None))


class BoundaryTest(unittest.TestCase):
    def test_shared_join(self):
        proof = (0.12, (0.2, 0.5, 0.8))
        a = atlas._Cell({"ok": proof, "maybe": proof}, {"other", "both", "only"})
        b = atlas._Cell({"ok": (0.05, proof[1]), "other": proof}, {"both", "maybe", "absent"})
        joined = atlas._join(a, b)
        self.assertEqual(joined.passed, {"ok": (0.05, proof[1])})
        self.assertEqual(joined.unknown, {"other", "both", "maybe"})
        b.passed["ok"] = (0.12, (0.1, 0.5, 0.8))
        with self.assertRaisesRegex(ArithmeticError, "decoder_inconsistent"):
            atlas._join(a, b)

    def test_ties_and_dominance(self):
        def point(site, margin, idx):
            return atlas._Point(("isolated", idx), site, margin, ())

        points = [
            point((2, 1), 0.1, 1),
            point((1, 2), 0.1 + 1e-14, 2),
            point((1, 3), 0.1, 3),
            point((1, 2), 0.02, 4),
            point((3, 2), 0.2, 5),
            point((3, 3), 0.12, 6),
        ]
        r = atlas._front(points)
        self.assertEqual(r, atlas._front(reversed(points)))
        self.assertEqual([p["ties"] for p in r["frontier"]], [2, 1])
        self.assertEqual(r["best"]["cost"], 5)
        self.assertEqual(r["frontier"][0]["positions"], {"A": 1, "B": 2})

    @unittest.skipUnless(os.environ.get("ATLAS_EXHAUSTIVE") == "1", "full load replay")
    def test_full_replay(self):
        # Compare identity sets, not just counts. No temporary files or archived keys.
        for case in limits.PROFILES:
            cells, _ = atlas._sweep(case)
            direct = {}
            for pf, cell in cells.items():
                passed = set()
                pending = set()
                for shape in limits.SHAPES:
                    result = screen.search(case, shape, pf)
                    passed.update(map(tuple, result["certificates"]))
                    pending.update(map(tuple, result["unresolved"]))
                self.assertEqual(set(cell.passed), passed)
                self.assertEqual(cell.unknown, pending)
                direct[pf] = (passed, pending | passed)
            if case is limits.BALANCED:
                for a in range(1, 11):
                    for b in range(41, 51):
                        joint = atlas._join(cells[a], cells[b])
                        both = direct[a][0] & direct[b][0]
                        self.assertEqual(set(joint.passed), both)
                        self.assertEqual(joint.unknown, (direct[a][1] & direct[b][1]) - both)


if __name__ == "__main__":
    unittest.main()
