"""Require KiCad CLI 10.0.8. Temporary lands test library linkage only."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from copperloop.chord import symbols

_HEADER = ["R0", "R1", "R2", "C0", "C1", "C2"]
_LANDS = {"KEYBUS_1x06": "Header_1x06", "SW_NO": "Key", "SIGNAL_DIODE": "Diode"}


def circuit(slots, diodes, header=None):
    pins = {"J1": list(header or _HEADER)}
    values = {"J1": "KEYBUS_1x06"}
    for index, slot in enumerate(slots):
        row, column = "R" + str(slot // 3), "C" + str(slot % 3)
        if index in diodes:
            link, diode, direction = diodes[index]
            pins[diode] = [link, column] if direction == 1 else [column, link]
            values[diode] = "SIGNAL_DIODE"
            column = link
        ref = f"SW{index + 1}"
        pins[ref] = [row, column]
        values[ref] = "SW_NO"
    return pins, values


def _fixture(root):
    # Only symbol files belong to the generator. Test-only footprint modules
    # live in a private temporary directory and are never part of a submission.
    (root / "chord.kicad_pro").write_text("{}")
    (root / "fp-lib-table").write_text(
        "(fp_lib_table (version 7)\n"
        '(lib (name "Chord") (type "KiCad") (uri "${KIPRJMOD}/Chord.pretty") '
        '(options "") (descr "")))\n'
    )
    lib = root / "Chord.pretty"
    lib.mkdir()
    for land in _LANDS.values():
        body = [
            f'(footprint "{land}" (version 20260206)(generator "test")(layer "F.Cu")',
            "(attr through_hole)",
        ]
        for n in range(6 if land == "Header_1x06" else 2):
            body.append(
                f'(pad "{n + 1}" thru_hole circle (at {2.54 * n} 0)(size 1.7 1.7)'
                '(drill 1)(layers "*.Cu" "*.Mask"))'
            )
        (lib / (land + ".kicad_mod")).write_text("\n".join([*body, ")", ""]))


class SymbolTests(unittest.TestCase):
    def test_order_independence(self):
        pins, values = circuit(range(9), {0: ("D0", "D1", 1)})
        files = symbols.emit(pins, values)
        self.assertEqual(set(files), {"chord.kicad_sch", "Chord.kicad_sym", "sym-lib-table"})
        self.assertEqual(
            files,
            symbols.emit(dict(reversed(pins.items())), dict(reversed(values.items()))),
        )
        self.assertEqual(len({symbols.root(), *(symbols.uid(r) for r in pins)}), len(pins) + 1)

    def test_invalid_topology(self):
        pins, values = circuit(range(9), {0: ("D0", "D1", 1)})
        for updates in (
            {"SW1": ["R0", "C0"]},
            {"SW1": ["C0", "R0"]},
            {"SW3": ["R0", "C1"]},
            {"SW4": ["R1", "D9"]},
            {"D1": ["R0", "D0"]},
            {"SW5": ["R2", "D0"]},
            {"J1": ["C0"] * 6},
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                symbols.emit(pins | updates, values)
        with self.assertRaises(ValueError):
            symbols.emit(pins, values | {"SW3": 'SW_NO"bad'})
        with self.assertRaises(ValueError):
            symbols.emit(*circuit(range(9), {i: (f"D{i}", f"D{i + 1}", 1) for i in range(3)}))

    @unittest.skipUnless(shutil.which("kicad-cli"), "needs KiCad 10.0.8")
    def test_native(self):
        cases = [
            circuit(range(9), {}),
            circuit([0, 2, 6, 8, 1, 3, 4, 5, 7], {6: ("D6", "D7", 1)}),
            circuit(range(9), {0: ("D0", "D1", 1), 8: ("D8", "D9", -1)}),
            circuit(range(8, -1, -1), {2: ("D4", "D6", -1), 5: ("D1", "D4", 1)}, _HEADER[::-1]),
        ]
        for i, (pins, values) in enumerate(cases):
            with self.subTest(case=i), TemporaryDirectory() as directory:
                root = Path(directory)
                _fixture(root)
                for path, data in symbols.emit(pins, values).items():
                    (root / path).write_bytes(data)
                self._check(root, pins, values)

    def _check(self, root, pins, values):
        env = os.environ.copy()
        if sys.platform == "darwin" and "FONTCONFIG_FILE" not in env:
            # The bundled macOS CLI can lack a default Fontconfig search path.
            config = root / "fonts.conf"
            config.write_text(
                '<?xml version="1.0"?><fontconfig><dir>/System/Library/Fonts</dir>'
                f"<cachedir>{escape(str(root))}</cachedir></fontconfig>"
            )
            env["FONTCONFIG_FILE"] = str(config)

        def native(*args):
            result = subprocess.run(
                ["kicad-cli", *args], cwd=root, env=env, capture_output=True, text=True, timeout=30
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertFalse(result.stderr.strip(), result.stderr)
            return result.stdout.strip()

        self.assertEqual(native("version"), "10.0.8")
        native(
            "sch", "erc", "--format", "json", "--severity-all", "-o", "erc.json", "chord.kicad_sch"
        )
        report = json.loads((root / "erc.json").read_bytes())
        self.assertEqual(len(report["sheets"]), 1)
        sheet = report["sheets"][0]
        self.assertEqual(sheet["violations"], [])
        self.assertEqual(sheet["uuid_path"], "/" + symbols.root())
        native(
            "sch", "export", "netlist", "--format", "kicadxml", "-o", "out.xml", "chord.kicad_sch"
        )
        xml = ElementTree.parse(root / "out.xml")
        observed = {}
        for net in xml.findall("./nets/net"):
            for node in net.findall("node"):
                self.assertEqual(node.get("pintype"), "passive")
                key = (node.get("ref"), int(node.get("pin")))
                self.assertNotIn(key, observed)
                observed[key] = net.get("name")
        expected = {
            (ref, pin): "/" + name for ref, nets in pins.items() for pin, name in enumerate(nets, 1)
        }
        self.assertEqual(observed, expected)
        parts = xml.findall("./components/comp")
        self.assertEqual({p.get("ref") for p in parts}, set(pins))
        for part in parts:
            ref = part.get("ref")
            self.assertEqual(part.findtext("value"), values[ref])
            self.assertEqual(part.findtext("footprint"), "Chord:" + _LANDS[values[ref]])
            self.assertEqual(part.findtext("tstamps"), symbols.uid(ref))


if __name__ == "__main__":
    unittest.main()
