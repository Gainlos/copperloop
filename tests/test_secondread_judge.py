"""Entirely made-up, single-sheet test circuits. No disk inputs or host tools."""

import unittest

from copperloop.secondread import judge as r

PATHS = {"pcb": "test.pcb", "schematic": "test.sch", "project": "test.pro"}


def example(job="CTL01-pull", hi=270, lo=560):
    cc = job.endswith("-cc")
    old = []
    old_labels = []
    new = []
    symbol = []
    csvlines = ["value,quantity,populate,reference,footprint"]
    root = "J1" if cc else "U3" if job == "CTL01-pull" else "J9"
    pads = []
    labels = []
    for index in range(2 if cc else 1):
        y = 10 + index * 10
        contact = ("A5", "B5")[index] if cc else "23" if root == "U3" else "3"
        bias = ("R1", "R2")[index] if cc else "R6" if root == "U3" else "R9"
        key = f"/S{index}"
        probe = f"/PROBE{index}"
        pin = f'(pad "{contact}" smd rect (at 0 {y}) (size 1 1) (layers "B.Cu") (net "{key}"))'
        pads.append(pin)
        labels.append(f'(pin passive line (at 0 {-y} 0) (number "{contact}"))')
        old_labels.append(f'(label "S{index}" (at 1 {y}))')
        old.append(
            f'(footprint "bias" (at 3 {y}) (layer "B.Cu") (property "Reference" "{bias}")'
            f'(pad "1" smd rect (at 0 0)(size 1 1)(layers "B.Cu")(net "{key}"))'
            f'(pad "2" smd rect (at 0 2)(size 1 1)(layers "B.Cu")(net "GND")))'
        )
        new.append(f'(segment (start 1 {y})(end 5 {y})(width 0.2)(layer "B.Cu")(net "{key}"))')
        new.append(
            f'(segment (start 6.65 {y})(end 6.65 {y + 2})(width 0.2)(layer "B.Cu")(net "{probe}"))'
        )
        new.append(
            f'(segment (start 6.65 {y + 1})(end 8.9 {y + 1})(width 0.2)(layer "B.Cu")(net "{probe}"))'
        )
        for counter, (val, net) in enumerate(((hi, key), (lo, "GND"))):
            ref = f"Z{index}{counter}"
            yy = y + 2 * counter
            props = (
                f'(property "Reference" "{ref}") (property "Value" "{val}k") '
                '(property "Footprint" "CopperLoop:R0603")'
            )
            new.append(
                f'(footprint "CopperLoop:R0603" (at 5.825 {yy}) (layer "B.Cu") {props}'
                f'(pad "1" smd rect (at -0.825 0)(size 0.8 1)(layers "B.Cu")(net "{net}"))'
                f'(pad "2" smd rect (at 0.825 0)(size 0.8 1)(layers "B.Cu")(net "{probe}")))'
            )
            symbol.append(
                f'(symbol (lib_id "R") (at 11 {yy}) {props})'
                f'(label "{net.lstrip("/")}" (at 10 {yy}))'
                f"(wire (pts(xy 12 {yy})(xy 14 {yy})))"
                f'(label "PROBE{index}" (at 14 {yy}))'
            )
            csvlines.append(f"{val}k,1,yes,{ref},CopperLoop:R0603")
        ref = f"PAD{index}"
        props = (
            f'(property "Reference" "{ref}") (property "Value" "MON{index + 1}") '
            '(property "Footprint" "CopperLoop:TP15")'
        )
        new.append(
            f'(footprint "CopperLoop:TP15" (at 8.9 {y + 1}) (layer "B.Cu") {props}'
            f'(pad "1" smd circle (at 0 0)(size 1.5 1.5)(layers "B.Cu" "B.Mask")(net "{probe}")))'
        )
        symbol.append(
            f'(symbol (lib_id "Tap") (at 20 {y}) {props}) (label "PROBE{index}" (at 20 {y}))'
        )
        csvlines.append(f"MON{index + 1},1,no,{ref},CopperLoop:TP15")
    old.append(
        f'(footprint "demo" (at 1 0)(layer "B.Cu")(property "Reference" "{root}")'
        + "".join(pads)
        + '(pad "4" smd rect (at 0 2)(size 1 1)(layers "B.Cu")(net "GND")))'
    )
    sch = (
        "(kicad_sch (lib_symbols "
        '(symbol "R" (pin passive line (at -1 0 0) (number "1"))(pin passive line (at 1 0 0)(number "2")))'
        '(symbol "Tap" (pin passive line (at 0 0 0)(number "1")))'
        '(symbol "A" (pin passive line (at 0 -2 0)(number "4"))' + "".join(labels) + "))"
        f'(symbol (lib_id "A") (at 1 0)(property "Reference" "{root}"))'
        '(label "GND" (at 1 2))' + "".join(old_labels)
    )
    pcb = "(kicad_pcb " + "".join(old)
    before = {
        "test.pcb": (pcb + ")").encode(),
        "test.sch": (sch + ")").encode(),
        "test.pro": b'{"board":{"clearance":1}}',
    }
    after = {
        "test.pcb": (pcb + "".join(new) + ")").encode(),
        "test.sch": (sch + "".join(symbol) + ")").encode(),
        "monitor-bom.csv": ("\n".join(csvlines) + "\n").encode(),
        "test.pro": before["test.pro"],
    }
    return before, after


class Checks(unittest.TestCase):
    def test_tasks(self):
        for job in r.WORK:
            values = (220, 1000) if job.endswith("cc") else (270, 560)
            a, b = example(job, *values)
            d = r.judge(a, b, PATHS, job)
            self.assertTrue(d["passed"], d)

    def test_numbering(self):
        a, b = example()
        for k, v in b.items():
            b[k] = (
                v.replace(b"Z01", b"Q122")
                .replace(b"U3", b"U888")
                .replace(b"3 10)", b"3.0 10)")
                .replace(b"\n", b"\r\n")
            )
        d = r.judge(a, b, PATHS, "CTL01-pull")
        self.assertTrue(d["passed"], d)

    def test_negative(self):
        cases = [
            ("test.pcb", b"(at 3 10)", b"(at 3.1 10)"),
            ("test.pcb", b'(net "/S0")', b'(net "GND")'),
            ("test.pcb", b"(size 1.5 1.5)", b"(size 1.4 1.4)"),
            ("test.pcb", b'(layer "B.Cu")', b'(layer "F.Cu")'),
            ("test.pcb", b"(end 8.9 11)", b"(end 7.1 11)"),
            ("test.sch", b'"560k"', b'"680k"'),
            ("test.sch", b'(label "S0" (at 10 10))', b'(label "GND" (at 10 10))'),
            ("test.pro", b"1", b"2"),
            ("monitor-bom.csv", b"1,no", b"1,yes"),
            ("monitor-bom.csv", b"1,yes", b"2,yes"),
            ("monitor-bom.csv", b"560k", b"820k"),
        ]
        for filename, x, y in cases:
            a, b = example()
            self.assertIn(x, b[filename])
            b[filename] = b[filename].replace(x, y, 1)
            d = r.judge(a, b, PATHS, "CTL01-pull")
            self.assertEqual(d["status"], "fail", (x, d))

    def test_no_intent_file(self):
        a, b = example()
        b["channels.json"] = b"no intent should be read"
        d = r.judge(a, b, PATHS, "CTL01-pull")
        self.assertTrue(d["passed"], d)

    def test_outside_scope(self):
        a, b = example()
        b["test.sch"] = b"invalid"
        self.assertIsNone(r.judge(a, b, PATHS, "CTL01-pull")["passed"])
        self.assertIsNone(r.judge(a, b, PATHS, "other")["passed"])

    def test_electrical(self):
        for v in ((2200, 100), (100, 820), (390, 820), (267, 820)):
            d = r.judge(*example("CTL01-pull", *v), PATHS, "CTL01-pull")
            self.assertFalse(d["passed"], d)


if __name__ == "__main__":
    unittest.main()
