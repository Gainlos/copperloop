"""Synthetic copper-only controls, with no netlist or route generator."""

import json
import unittest

from copperloop.chord.contact import analyze

F, B = "F.Cu", "B.Cu"
PADS = [["J", "2", 12, 15], ["J", "10", 24, 15], ["X", "a", 18, 6], ["X", "b", 18, 20]]
HORIZONTAL = [F, 12, 15, 24, 15]
VERTICAL = [B, 18, 6, 18, 20]
H = [["J", "10"], ["J", "2"]]
V = [["X", "a"], ["X", "b"]]


class Connectivity(unittest.TestCase):
    def test_bare_pads_and_complete_break(self):
        pads = PADS[:2]
        self.assertEqual(analyze(pads, [], [])["groups"], [[H[0]], [H[1]]])
        line = analyze(pads, [HORIZONTAL], [])
        self.assertEqual(line["groups"], [H])
        self.assertEqual(line["length_um"], 12 * 1270)
        self.assertEqual(line["via_count"], 0)

    def test_crossing_requires_shared_layer_or_barrel(self):
        separate = analyze(PADS, [HORIZONTAL, VERTICAL], [])
        self.assertEqual(separate["groups"], [H, V])
        joined = analyze(PADS, [HORIZONTAL, [F, *VERTICAL[1:]]], [])
        self.assertEqual(joined["groups"], [H + V])
        via = analyze(PADS, [HORIZONTAL, VERTICAL], [[18, 15]])
        self.assertEqual(via["groups"], [H + V])
        self.assertEqual(via["via_count"], 1)
        self.assertEqual(via["length_um"], (12 + 14) * 1270)
        self.assertEqual(via["redundant_vias"], [])
        self.assertEqual(via["overlap_um"], 0)
        self.assertEqual(json.loads(json.dumps(via)), via)

    def test_midspan_pad_joins_both_layers(self):
        pads = PADS + [["Z", "9", 18, 15]]
        result = analyze(pads, [HORIZONTAL, VERTICAL], [])
        self.assertEqual(result["groups"], [H + V + [["Z", "9"]]])

    def test_tee_has_no_explicit_split(self):
        front = [F, 18, 6, 18, 15]
        self.assertEqual(analyze(PADS[:3], [HORIZONTAL, front], [])["groups"], [H + [V[0]]])
        with self.assertRaisesRegex(ValueError, "open_end"):
            analyze(PADS[:3], [HORIZONTAL, [B, *front[1:]]], [])

    def test_split_direction_and_order_do_not_change_result(self):
        base = analyze(PADS, [HORIZONTAL, VERTICAL], [])
        legs = [[B, 18, 20, 18, 11], [F, 24, 15, 20, 15], [F, 12, 15, 20, 15], [B, 18, 11, 18, 6]]
        self.assertEqual(analyze(PADS[::-1], legs, []), base)

    def test_spanning_barrel_transitions(self):
        routes = [[F, 12, 15, 16, 15], [B, 16, 15, 20, 15], [F, 24, 15, 20, 15]]
        wires = analyze(PADS[:2], routes, [[20, 15], [16, 15]])
        self.assertEqual(wires["groups"], [H])
        self.assertEqual(wires["via_count"], 2)
        self.assertEqual(wires["length_um"], 15240)
        with self.assertRaisesRegex(ValueError, "open_end"):
            analyze(PADS[:2], routes, [[16, 15]])

    def test_pad_and_neighbouring_barrel_touch_by_30_um(self):
        result = analyze(PADS[:2], [[F, 13, 15, 24, 15]], [[13, 15]])
        self.assertEqual(result["groups"], [H])
        self.assertEqual(result["redundant_vias"], [[13, 15]])
        self.assertEqual(result["via_count"], 1)

    def test_diagonal_pad_contact_has_less_than_four_um_overlap(self):
        for x, y in ((13, 15), (13, 16), (11, 14)):
            self.assertEqual(analyze([PADS[0], ["J", "10", x, y]], [], [])["groups"], [H])
        self.assertEqual(
            analyze([PADS[0], ["J", "10", 14, 15]], [], [])["groups"], [[H[0]], [H[1]]]
        )

    def test_spacing_is_checked_after_connectivity(self):
        # Adjacent pad and track leave just 1270 - 900 - 150 = 220 um.
        pads = PADS[:2] + [["M", "1", 18, 16]]
        with self.assertRaisesRegex(ValueError, "copper_spacing"):
            analyze(pads, [HORIZONTAL], [])
        # A return path through the back changes the net-blind physical group.
        routed = [HORIZONTAL, [B, 18, 16, 24, 16], [B, 24, 16, 24, 15]]
        self.assertEqual(analyze(pads, routed, [])["groups"], [H + [["M", "1"]]])

    def test_distinct_layer_coincidence_is_not_overlap(self):
        p = [["A", "1", 4, 9], ["A", "2", 20, 9], ["B", "1", 8, 4], ["B", "2", 16, 4]]
        t = [[F, 4, 9, 20, 9], [B, 8, 4, 8, 9], [B, 8, 9, 16, 9], [B, 16, 9, 16, 4]]
        result = analyze(p, t, [])
        self.assertEqual(len(result["groups"]), 2)
        self.assertEqual(result["overlap_um"], 0)

    def test_duplicate_lines_cannot_hide_a_dangling_tip(self):
        wire = analyze(PADS[:2], [HORIZONTAL, [F, 20, 15, 14, 15]], [])
        self.assertEqual(wire["groups"], [H])
        self.assertEqual(wire["length_um"], 18 * 1270)
        self.assertEqual(wire["overlap_um"], 6 * 1270)
        with self.assertRaisesRegex(ValueError, "open_end"):
            analyze(
                PADS[:2],
                [HORIZONTAL, [F, 24, 15, 12, 15], [F, 24, 15, 26, 15], [F, 26, 15, 24, 15]],
                [],
            )

    def test_edge_allowance_depends_on_local_radius(self):
        # Pads are legal two steps in. A via may be one step in.
        p = [["A", "1", 2, 2], ["A", "2", 74, 58]]
        t = [[F, 2, 2, 1, 2], [F, 1, 2, 1, 12], [B, 1, 12, 74, 12], [B, 74, 12, 74, 58]]
        self.assertEqual(analyze(p, t, [[1, 12]])["groups"], [[["A", "1"], ["A", "2"]]])


class Rejections(unittest.TestCase):
    def test_tail_or_mid_segment_cut(self):
        for lines in ([[F, 12, 15, 23, 15]], [[F, 12, 15, 17, 15], [F, 19, 15, 24, 15]]):
            with self.assertRaisesRegex(ValueError, "open_end"):
                analyze(PADS[:2], lines, [])

    def test_lone_holes_and_unconnected_back(self):
        for p in ([5, 9], [18, 15]):
            with self.assertRaisesRegex(ValueError, "open_end"):
                analyze(PADS[:2], [HORIZONTAL], [p])

    def test_islands_with_no_open_ends(self):
        isolated = [[F, 4, 4, 10, 4], [F, 10, 4, 10, 10], [F, 10, 10, 4, 10], [F, 4, 10, 4, 4]]
        with self.assertRaisesRegex(ValueError, "copper_island"):
            analyze(PADS, isolated, [])
        with self.assertRaisesRegex(ValueError, "copper_island"):
            analyze(PADS, [[F, 4, 4, 10, 4], [B, 4, 4, 10, 4]], [[4, 4], [10, 4]])

    def test_stacked_drill_rejection(self):
        for pads, vias in (
            (PADS + [["Q", "3", 12, 15]], []),
            (PADS, [[12, 15]]),
            (PADS, [[8, 8], [8, 8]]),
        ):
            with self.assertRaisesRegex(ValueError, "stacked_drill"):
                analyze(pads, [], vias)

    def test_copper_edge_rejection(self):
        for pos in ([1, 10], [2, 1], [75, 50], [74, 59], [2, -1]):
            with self.assertRaisesRegex(ValueError, "copper_edge"):
                analyze([["A", "1", *pos]], [], [])
        for x, y in ((0, 10), (10, 0), (76, 10), (10, 60)):
            with self.assertRaisesRegex(ValueError, "copper_edge"):
                analyze(PADS, [], [[x, y]])
            with self.assertRaisesRegex(ValueError, "copper_edge"):
                analyze(PADS, [[F, x, y, 20, y]], [])

    def test_malformed_rows_types_and_terminals(self):
        for args in (
            (tuple(PADS), [], []),
            (PADS, None, []),
            (PADS, [], 0),
            ([["R", "1", 2]], [], []),
            ([["R", 1, 3, 3]], [], []),
            ([["", "1", 3, 3]], [], []),
            ([["R", "1", True, 3]], [], []),
            ([["R", "1", 3.0, 3]], [], []),
            (PADS + [["J", "2", 5, 6]], [], []),
            (PADS, [[F, 3, 3, 3, 3]], []),
            (PADS, [[F, 3, 3, 7, 7]], []),
            (PADS, [["In1.Cu", 3, 3, 3, 6]], []),
            (PADS, [[F, 3, 3, 3, 6.0]], []),
            (PADS, [], [[3]]),
            (PADS, [], [[3, False]]),
        ):
            with self.subTest(case=args), self.assertRaises(ValueError):
                analyze(*args)


if __name__ == "__main__":
    unittest.main()
