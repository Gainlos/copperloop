"""Small synthetic KiCad trees exercise the reader without a catalog or KiCad."""

import json

import pytest

from copperloop.leverboard.build import pro
from copperloop.leverboard.parts import bom
from copperloop.veloboard import readback, sheet, template

PCB = "board.kicad_pcb"
SCH = "board.kicad_sch"


def _footprint(ref, item, codes):
    x, y = template.PLACES[ref]
    pitch = {"D2": 10.16, "D3": 10.16, "R16": 10.16, "Q1": 5.45}.get(
        ref, 5.08 if ref.startswith("J") else 0
    )
    probe = ref.startswith("TP")
    attr = "through_hole" if pitch else "smd"
    if probe:
        attr = "exclude_from_pos_files exclude_from_bom"
    result = [
        f'''(footprint "Lab:{ref}" (layer "F.Cu")(at {x + 80:g} {y + 60:g})(attr {attr})
        (property "Reference" "{ref}")(property "Value" "{item["value"]}")
        (property "MPN" "{item["mpn"]}")(property "Manufacturer" "Lab")
        (sheetfile "board.kicad_sch")(path "/{sheet.uid(ref)}")'''
    ]
    if ref == "U5":
        result.extend(
            ['(pad "" smd rect(layers "F.Paste"))'] * 4 + ['(pad "" smd rect(layers "F.Mask"))']
        )
    for i, net in enumerate(item["nets"]):
        if pitch:
            body = f'thru_hole circle(at {i * pitch:g} 0)(drill 1.3)(layers "*.Cu" "*.Mask")'
        elif probe:
            body = 'smd circle(at 0 0)(size 1.5 1.5)(layers "F.Cu" "F.Mask")'
        elif i == 8:
            body = 'smd rect(at 0 0)(layers "F.Cu")'
        else:
            left = i < (min(len(item["nets"]), 8) + 1) // 2
            xy = f"-1 {i}" if left else f"1 {-i}"
            body = f'smd rect(at {xy})(layers "F.Cu" "F.Mask" "F.Paste")'
        result.append(f'(pad "{i + 1}" {body}(net {codes[net]} "{net}")(pinfunction "P{i + 1}"))')
    return "".join(result) + ")"


@pytest.fixture(scope="module")
def fixture():
    parts = {}
    for ref, (_, _, signals) in sheet.SITES.items():
        nets = signals.split()
        parts[ref] = dict(
            manufacturer="Lab",
            footprint="Lab:" + ref,
            mpn="DNP" if ref.startswith("TP") else "part_" + ref,
            value="val_" + ref,
            nets=nets,
            pins=[f"P{i + 1}" for i in range(len(nets))],
        )
    files = sheet.render(parts)
    files["bom.csv"] = bom({r: d for r, d in parts.items() if not r.startswith("TP")})
    files["board.kicad_pro"] = pro()
    names = sorted({net for p in parts.values() for net in p["nets"]})
    codes = {name: i + 1 for i, name in enumerate(names)}
    board = [
        """(kicad_pcb(general(thickness 1.6))(layers (0 "F.Cu" signal)(2 "B.Cu" signal))
              (gr_rect(start 80 60)(end 166.5 111.5)(layer "Edge.Cuts"))(net 0 "")"""
    ]
    for net, i in codes.items():
        board.append(
            f'(net {i} "{net}")(segment(net {i})(start 85 {60 + i})(end 90 {60 + i})(width 0.3)(layer "F.Cu"))'
        )
    board.append('(via(at 85 61)(layers "F.Cu" "B.Cu")(size 0.6)(drill 0.3)(net 1))')
    for ref, item in parts.items():
        board.append(_footprint(ref, item, codes))
    for i, xy in enumerate(
        ("99.1 92.1", "105.5 92.1", "126.1 92.1", "141.5 94.2", "162.6 92.1", "162.6 66.3"), 1
    ):
        board.append(f'(gr_text "TP{i}"(at {xy})(layer "F.SilkS"))')
    for start, marks in [(86.5, "+ -"), (110.7, "12V 5V G"), (135.4, "S G"), (154.8, "A K")]:
        for i, m in enumerate(marks.split()):
            board.append(f'(gr_text "{m}"(at {start + i * 5.08:g} 99.2)(layer "F.SilkS"))')
    for side in ("F.Cu", "B.Cu"):
        board.append(f'''(zone(net {codes["GND"]})(net_name "GND")(layer "{side}")
              (connect_pads yes(clearance 0.23))(min_thickness 0.25)(fill yes)
              (polygon(pts(xy 80.55 60.55)(xy 165.95 60.55)(xy 165.95 110.95)(xy 80.55 110.95)))
              (filled_polygon(layer "{side}")(pts(xy 81 61)(xy 165 61)(xy 165 110))))''')
    files[PCB] = ("".join(board) + ")").encode()
    return files, parts


def test_project_inventory(fixture):
    data = readback.inspect(*fixture)
    assert json.loads(json.dumps(data)) == dict(
        components=60,
        pads=140,
        connections=140,
        nets=26,
        segments=26,
        vias=1,
        filled={"F.Cu": 1, "B.Cu": 1},
    )


@pytest.mark.parametrize(
    ("file", "original", "replacement"),
    [
        ("board.kicad_pro", "0.25", "0.15"),
        ("bom.csv", "part_J1,", "wrong,"),
        ("Velo.kicad_sym", '"val_U1"', '"changed"'),
        ("sym-lib-table", "KIPRJMOD", "OTHER"),
        (SCH, '(global_label "BAT"', '(global_label "GND"'),
        (SCH, "(dnp no)", "(dnp yes)"),
        (SCH, "(at 31.75000 93.98000 0)", "(at 32 93.98000 0)"),
        (SCH, "(wire", "(removed"),
        (PCB, "(at 86.5 105.9)", "(at 86.6 105.9)"),
        (PCB, "(at 5.08 0)", "(at -5.08 0)"),
        (PCB, '(gr_text "12V"', '(gr_text "5V"'),
        (PCB, "(at 141.5 94.2)", "(at 142 97)"),
        (PCB, "(via(at 85 61)", "(via(at 0 0)"),
        (PCB, "(xy 165 110)", "(xy 82 61)"),
        (PCB, "(size 1.5 1.5)", "(size 1 1)"),
        (PCB, "exclude_from_bom", "dnp"),
        (PCB, "(attr smd)", "(attr smd dnp)"),
        (PCB, '(layers "F.Mask")', '(layers "F.Cu")'),
        (PCB, '(pinfunction "P1")', '(pinfunction "P2")'),
        (PCB, '(net 1 "BAT")', '(net 1 "X")'),
        (PCB, '(property "Value" "val_R1")', '(property "Value" "val_R2")'),
        (PCB, '(path "/', '(path "/bad'),
        (PCB, '(filled_polygon(layer "B.Cu")', '(filled_polygon(layer "F.Cu")'),
        (PCB, "(filled_polygon", "(empty"),
        (PCB, "(kicad_pcb", "(kicad_pcb("),
    ],
)
def test_single_mutation(fixture, file, original, replacement):
    files, parts = fixture
    assert original.encode() in files[file]
    edited = files[file].replace(original.encode(), replacement.encode(), 1)
    with pytest.raises(ValueError):
        readback.inspect({**files, file: edited}, parts)


def test_no_extra_files_or_bare_probes_in_bill(fixture):
    files, parts = fixture
    with pytest.raises(ValueError, match="file set"):
        readback.inspect({**files, "extra": b""}, parts)
    with pytest.raises(ValueError, match="BOM"):
        readback.inspect({**files, "bom.csv": bom(parts)}, parts)
