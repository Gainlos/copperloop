"""Independent root-sheet reader for our synthetic Dock materials."""

import json
import re
import unittest
from copy import deepcopy
from decimal import Decimal
from uuid import UUID

from copperloop.docking import diagram


def _part(mpn, nets, pins=None):
    return {
        "mpn": mpn,
        "footprint": "Dock:FP_" + mpn,
        "nets": nets,
        "pins": pins if pins is not None else ["1", "2"],
    }


def _parts(count=6, adc="ADS1015"):
    parts = {
        "J1": _part("PWR02", ["VIN", "GND"], ["VIN", "GND"]),
        "U1": _part(
            "REG-5P", ["VIN", "GND", "VIN", None, "VOUT"], ["IN", "GND", "EN", "NC", "OUT"]
        ),
        "J2": _part("PEN02", ["VOUT", "SENSE"], ["SUPPLY", "RETURN"]),
        "R1": _part("R-SHUNT", ["SENSE", "GND"]),
        "U2": _part(
            adc,
            ["GND", None, "GND", "SENSE", "GND", None, None, "VOUT", "SDA", "SCL"],
            [
                "ADDR",
                "ALERT/RDY",
                "GND",
                *(
                    ["AIN0", "AIN1", "AIN2", "AIN3"]
                    if adc == "ADS1015"
                    else ["AINP", "AINN", "NC", "NC"]
                ),
                "VDD",
                "SDA",
                "SCL",
            ],
        ),
        "R2": _part("R-BUS", ["VOUT", "SDA"]),
        "R3": _part("R-BUS", ["VOUT", "SCL"]),
        "J3": _part("BUS03", ["SDA", "SCL", "GND"], ["SDA", "SCL", "GND"]),
    }
    for k in range(count):
        parts[f"C{k + 1}"] = _part(f"CAP-FIXTURE-{k + 1}", ["VIN" if k == 0 else "VOUT", "GND"])
    return parts


def _parse(raw):
    """Parse only these generated drawings, without a dependency on KiCad."""
    stack = [[]]
    for token in re.findall(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', raw):
        if token == "(":
            stack.append([])
        elif token == ")":
            item = stack.pop()
            stack[-1].append(item)
        else:
            stack[-1].append(json.loads(token) if token.startswith('"') else token)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("unbalanced")
    return stack[0][0]


def _many(node, name):
    return [v for v in node[1:] if type(v) is list and v and v[0] == name]


def _one(node, name):
    (result,) = _many(node, name)
    return result


def _xy(node):
    return tuple(Decimal(v) for v in node[1:3])


def _elements(node):
    yield node
    for child in node:
        if type(child) is list:
            yield from _elements(child)


class DrawingTest(unittest.TestCase):
    def _verify(self, parts):
        source = diagram.render(parts)
        root = _parse(source)
        self.assertEqual(root[0], "kicad_sch")
        self.assertEqual(_one(root, "version")[1], "20250114")
        self.assertEqual(_one(root, "uuid")[1], diagram.ROOT)
        ids = [v[1] for v in _elements(root) if v[0] == "uuid"]
        self.assertEqual(len(ids), len(set(ids)))
        for uuid in ids:
            self.assertEqual(UUID(uuid).version, 5)

        embedded = {s[1]: s for s in _many(_one(root, "lib_symbols"), "symbol")}
        self.assertEqual(len(embedded), len(parts))
        self.assertTrue(all(name.startswith("Dock:") for name in embedded))
        external = _parse(diagram.library(parts))
        self.assertEqual(external[0], "kicad_symbol_lib")
        for item in _many(external, "symbol"):
            self.assertEqual(embedded["Dock:" + item[1]][2:], item[2:])
        self.assertIn("${KIPRJMOD}/Dock.kicad_sym", diagram.TABLE)

        instances = {}
        pads = {}
        for device in _many(root, "symbol"):
            prop = {q[1]: q for q in _many(device, "property")}
            ref = prop["Reference"][2]
            self.assertNotIn(ref, instances)
            instances[ref] = device
            item = parts[ref]
            self.assertEqual(prop["Value"][2], item["mpn"])
            self.assertEqual(prop["MPN"][2], item["mpn"])
            self.assertEqual(_one(_one(prop["MPN"], "effects"), "hide")[1], "yes")
            self.assertEqual(prop["Footprint"][2], item["footprint"])
            self.assertEqual(_one(device, "uuid")[1], diagram.uid(ref))
            project = _one(_one(device, "instances"), "project")
            self.assertEqual(project[1], "dock")
            self.assertEqual(_one(project, "path")[1], "/" + diagram.ROOT)
            self.assertEqual(_one(_one(project, "path"), "reference")[1], ref)
            x, y = _xy(_one(device, "at"))
            self.assertEqual(_one(device, "at")[3], "0")
            lib = embedded[_one(device, "lib_id")[1]]
            pins = [pin for section in _many(lib, "symbol") for pin in _many(section, "pin")]
            self.assertEqual(len(pins), len(item["nets"]))
            self.assertEqual(
                [int(p[1]) for p in _many(device, "pin")], list(range(1, len(pins) + 1))
            )
            for n, pin in enumerate(pins):
                self.assertEqual(_one(pin, "number")[1], str(n + 1))
                self.assertEqual(_one(pin, "name")[1], item["pins"][n])
                self.assertNotEqual(pin[1], "power_in")
                u, v = _xy(_one(pin, "at"))
                point = x + u, y - v
                self.assertNotIn(point, pads)
                pads[point] = item["nets"][n]
        self.assertEqual(set(instances), set(parts))

        marks = {_xy(_one(p, "at")) for p in _many(root, "no_connect")}
        self.assertEqual(marks, {point for point, label in pads.items() if label is None})
        labels = {_xy(_one(obj, "at")): obj[1] for obj in _many(root, "global_label")}
        self.assertEqual(len(labels), len(_many(root, "global_label")))
        self.assertFalse(_many(root, "label"))
        self.assertFalse(_many(root, "junction"))
        self.assertFalse(marks & set(labels))
        spans = []
        wired = set()
        for wire in _many(root, "wire"):
            start, end = map(_xy, _many(_one(wire, "pts"), "xy"))
            self.assertIn(start, pads)
            self.assertNotIn(start, wired)
            self.assertNotIn(end, pads)
            self.assertEqual(labels.pop(end), pads[start])
            self.assertEqual(start[1], end[1])
            self.assertEqual(abs(start[0] - end[0]), Decimal("3.81"))
            a, b = sorted((start[0], end[0]))
            for y, left, right in spans:
                self.assertTrue(y != start[1] or b < left or a > right)
            self.assertFalse(any(y == start[1] and a <= x <= b for x, y in marks))
            spans.append((start[1], a, b))
            wired.add(start)
        self.assertEqual(wired, set(pads) - marks)
        self.assertFalse(labels)

    def test_variants(self):
        for count in range(3, 9):
            for adc in ("ADS1015", "ADS1014"):
                with self.subTest(count=count, adc=adc):
                    self._verify(_parts(count, adc))

    def test_stability_across_order_and_component_options(self):
        parts = _parts()
        saved = deepcopy(parts)
        scrambled = dict(reversed(parts.items()))
        self.assertEqual(diagram.render(scrambled), diagram.render(parts))
        self.assertEqual(diagram.library(scrambled), diagram.library(parts))
        self.assertEqual(saved, parts)
        self.assertIn(diagram.uid("U2"), diagram.render(_parts(3, "ADS1014")))
        self.assertIn(diagram.uid("U2"), diagram.render(_parts(8, "ADS1015")))

    def test_pin_labels_and_escaping(self):
        parts = _parts(4)
        parts["C1"]["mpn"] = 'X"Y'
        parts["U2"]["nets"][5] = "GND"
        parts["U2"]["pins"][1] = "~{ALERT}/RDY"
        self._verify(parts)

    def test_invalid_pin_count_rejected_before_emission(self):
        parts = _parts()
        parts["U1"]["pins"].pop()
        with self.assertRaises(ValueError):
            diagram.render(parts)


if __name__ == "__main__":
    unittest.main()
