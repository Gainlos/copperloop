"""Synthetic in-memory submissions only, without native EDA execution."""

from copy import deepcopy
from itertools import combinations, product
from random import Random

import pytest

from copperloop.chord import assembly, decoder
from copperloop.panel import intake

PCB = "chord.kicad_pcb"
SCH = "chord.kicad_sch"
SLOTS = list(range(9))
DIODES = [1, -1] + [0] * 7
TABLE = list(range(511)) + [65535]
WIRES = {
    "tracks": [
        ["R0", "F.Cu", 1, 1, 75, 1],
        ["D0", "B.Cu", 22, 18, 20, 18],
        ["D1", "F.Cu", 75, 59, 75, 2],
        ["C2", "B.Cu", 2, 59, 1, 59],
    ],
    "vias": [["C1", 1, 1], ["R2", 75, 59]],
}


def bundle(slots=SLOTS, diodes=DIODES, wires=WIRES, table=TABLE):
    return assembly.emit(slots, diodes, wires) | {decoder.FILE: decoder.emit(table)}


@pytest.fixture(scope="module")
def good():
    return bundle()


def test_custom_wiring_recovered_in_order_with_no_mutation(good):
    original = deepcopy(good)
    result = intake.read(dict(reversed(good.items())))
    assert result == dict(slots=SLOTS, diodes=DIODES, wires=WIRES, table=TABLE)
    result["wires"]["tracks"][0][0] = "C1"
    result["diodes"][0] = 0
    assert intake.read(good)["wires"] == WIRES and good == original


def test_empty_and_maximum_wire_counts_no_functional_validation():
    # A disconnected board and a constant decoder remain scoreable failures.
    empty = {"tracks": [], "vias": []}
    table = [0] * 512
    bare = intake.read(bundle(diodes=[0] * 9, wires=empty, table=table))
    assert bare == dict(slots=SLOTS, diodes=[0] * 9, wires=empty, table=table)
    packed = {"tracks": [["C2", "B.Cu", 75, 59, 74, 59]] * 600, "vias": [["C2", 75, 59]] * 90}
    maximum = intake.read(bundle(wires=packed))
    assert maximum["wires"] == packed


def test_every_diode_location_and_orientation_with_permuted_keys():
    rng = Random(34)
    empty = {"tracks": [], "vias": []}
    checked = 0
    for count in range(3):
        for sites in combinations(range(9), count):
            for signs in product((-1, 1), repeat=count):
                slots = rng.sample(range(9), 9)
                directions = [0] * 9
                for k, d in zip(sites, signs, strict=True):
                    directions[k] = d
                assert intake.read(bundle(slots, directions, empty)) == {
                    "slots": slots,
                    "diodes": directions,
                    "wires": empty,
                    "table": TABLE,
                }
                checked += 1
    assert checked == 163


def test_exact_file_set_and_every_byte(good):
    assert len(good) == 11
    for name in good:
        absent = good.copy()
        del absent[name]
        with pytest.raises(ValueError):
            intake.read(absent)
        with pytest.raises(ValueError):
            intake.read(good | {name: good[name] + b" "})
    with pytest.raises(ValueError):
        intake.read(good | {"readme.txt": b"extra"})


@pytest.mark.parametrize(
    "key",
    ["../chord.kicad_pcb", "/tmp/x", "Chord.kicad_pcb", "site/project", "x\x00y", True, b"board"],
)
def test_unsafe_name_rejected_without_echoing_it(good, key):
    broken = good.copy()
    broken[key] = broken.pop(PCB)
    with pytest.raises(ValueError, match="^file_set$"):
        intake.read(broken)


def changed(good, path, old, new):
    raw = good[path]
    assert old in raw
    return good | {path: raw.replace(old, new, 1)}


@pytest.mark.parametrize(
    "path,target,replacement",
    [
        ("fp-lib-table", b"${KIPRJMOD}/Chord.pretty", b"/some/other/library"),
        ("sym-lib-table", b"${KIPRJMOD}/Chord.kicad_sym", b"/some/other/library"),
        ("chord.kicad_pro", b'"min_clearance": 0.25', b'"min_clearance": 0.01'),
        ("bom.csv", b"D1,SIGNAL_DIODE", b"D1,SW_NO"),
        ("Chord.kicad_sym", b'(name "K"', b'(name "A"'),
        ("Chord.pretty/Diode.kicad_mod", b"(drill 0.9)", b"(drill 0.7)"),
        (SCH, b'(name "A"', b'(name "K"'),
        (SCH, b'(label "R0"', b'(label "R1"'),
        (decoder.FILE, b"#include <stdint.h>", b'#include "other.h"'),
        (decoder.FILE, b"0x0001", b"0x0200"),
        (decoder.FILE, b"0x0001", b"0x000a"),
        (decoder.FILE, b"#endif", b"/* added text */\n#endif"),
        (PCB, b"(pad_to_mask_clearance 0)", b"(pad_to_mask_clearance 1)"),
        (PCB, b'(layer "F.Cu")', b'(layer "B.Cu")'),
        (PCB, b"(at 85.32 75.86)", b"(at 86.59 75.86)"),
        (PCB, b"(at 92.94 75.86)", b"(at 92.94 77.13)"),
        (PCB, b"(at 7.62 0)(size", b"(at 7.63 0)(size"),
        (PCB, b'(pad "1"', b'(pad "2"'),
        (PCB, b'(net "/R0")', b'(net "/R2")'),
        (PCB, b'(net "/D0")', b'(net "/D1")'),
        (PCB, b'(property "Reference" "SW1"', b'(property "Reference" "SW2"'),
        (PCB, b'(width 0.3)(layer "F.Cu")', b'(width 0.3)(layer "In1.Cu")'),
        (PCB, b'(width 0.3)(layer "F.Cu")', b'(width 0.4)(layer "F.Cu")'),
        (PCB, b'(layers "F.Cu" "B.Cu")', b'(layers "B.Cu" "F.Cu")'),
        (PCB, b"(size 0.8)(drill 0.4)", b"(size 0.9)(drill 0.4)"),
        (PCB, b"(segment(start 66.27 54.27)", b"(segment(start 66.28 54.27)"),
        (PCB, b"(segment(start 66.27 54.27)", b"(segment(start 65.00 54.27)"),
        (PCB, b"(end 160.25 54.27)", b"(end 161.52 54.27)"),
        (PCB, b"(end 160.25 54.27)", b"(end 160.25 55.54)"),
        (PCB, b"(end 160.25 54.27)", b"(end 66.27 54.27)"),
        (PCB, b"(via(at 66.27 54.27)", b"(via(at 66.27 54.28)"),
        (PCB, b'(layer "F.Cu")(net "/R0")', b'(layer "F.Cu")(net "/D8")'),
        (PCB, b'(layer "F.Cu")(net "/R0")', b'(layer "F.Cu")(net "/R9")'),
        (PCB, b'(layer "F.Cu")(net "/R0")', b'(layer "F.Cu")(net "/other")'),
        (PCB, b'(generator "copperloop")', b'(generator "other")'),
        (PCB, b'(gr_text "K2"', b'(gr_text "K7"'),
        (PCB, b"(general", b"(extra 0)\n(general"),
    ],
)
def test_format_and_mixed_content(good, path, target, replacement):
    with pytest.raises(ValueError):
        intake.read(changed(good, path, target, replacement))


def test_wrong_polarity_on_only_one_side_or_mixed_submission(good):
    other = bundle(diodes=[-1, 1] + [0] * 7)
    assert intake.read(other)["diodes"] == [-1, 1] + [0] * 7
    for path in (SCH, PCB):
        with pytest.raises(ValueError):
            intake.read(good | {path: other[path]})
    renamed = bundle(slots=[1, 0, *range(2, 9)])
    with pytest.raises(ValueError):
        intake.read(good | {PCB: renamed[PCB]})


def test_wiring_can_change_without_any_router_origin(good):
    legal = changed(good, PCB, b"(end 160.25 54.27)", b"(end 158.98 54.27)")
    result = intake.read(legal)
    assert result["wires"]["tracks"][0] == ["R0", "F.Cu", 1, 1, 74, 1]
    assert bundle(**result) == legal


@pytest.mark.parametrize(
    "raw",
    [
        b"(" * 130000,
        b"\n" * 100000,
        b"x" * 131073,
        b"\xff" * 1024,
        b"",
        bytearray(b"board"),
        "text",
        None,
    ],
)
def test_bounded_records_and_file_types(good, raw):
    with pytest.raises(ValueError):
        intake.read(good | {PCB: raw})


def test_excess_wire_count_and_incomplete_records(good):
    for key, size, marker in (("tracks", 600, b"(segment("), ("vias", 90, b"(via(")):
        wires = {"tracks": [], "vias": []}
        wires[key] = [WIRES[key][0]] * size
        maximum = bundle(wires=wires)
        raw = maximum[PCB]
        line = next(x for x in raw.splitlines(keepends=True) if x.startswith(marker))
        with pytest.raises(ValueError):
            intake.read(maximum | {PCB: raw.replace(line, line + line, 1)})
    with pytest.raises(ValueError):
        intake.read(good | {PCB: b"\n".join(good[PCB].split(b"\n")[:163] + [b")", b""])})
