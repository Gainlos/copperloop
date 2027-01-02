"""Tiny local two-pad coupon. DRC gates and DC ambiguity in a real KiCad save."""

import shutil

import pytest
import sexpdata as sx

from copperloop.board import child, children, read_board, refill
from copperloop.sheetdc import shapes, solver

pytestmark = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="requires KiCad 10")


def coupon(path, width):
    def pad(i, x):
        return f"""(footprint "Sheet:Test" (layer "F.Cu") (at {x} 10)
        (property "Reference" "J{i}" (at 0 0 0) (layer "F.SilkS") (hide yes))
        (property "Value" "Test" (at 0 0 0) (layer "F.Fab") (hide yes))
        (pad "1" smd rect (at 0 0) (size 2 2) (layers "F.Cu" "F.Mask") (net 1 "rail")))"""

    trace = (
        f'(segment (start 5 10) (end 15 10) (width {width}) (layer "F.Cu") (net 1))'
        if width
        else ""
    )
    if width is None:
        trace = '(segment (start 5 10) (end 9 10) (width 1) (layer "F.Cu") (net 1))'
    path.write_text(f"""(kicad_pcb (version 20241229) (generator "copperloop")
    (general (thickness 1.6))
    (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
    (setup (stackup (layer "F.Cu" (type "copper") (thickness 0.035))
    (layer "dielectric 1" (type "core") (thickness 1.53) (material "FR4"))
    (layer "B.Cu" (type "copper") (thickness 0.035))))
    (net 0 "") (net 1 "rail")
    {pad(1, 5)} {pad(2, 15)}
    (gr_rect (start 1 5) (end 19 15) (stroke (width 0.05) (type default))
      (fill no) (layer "Edge.Cuts"))
    {trace})""")
    d = refill(path)
    assert not [v["type"] for v in d["violations"] if v["severity"] == "error"]
    return read_board(path), len(d["unconnected_items"])


def test_native_sheetdc_open_width_and_tamper(tmp_path):
    def voltage(root, pitch=50, phase=0.5):
        return solver.solve(shapes.read(root), "rail", ["J1.1", "J2.1"], pitch, phase, False)["mv"][
            "J1.1"
        ]

    broken, n = coupon(tmp_path / "gap.kicad_pcb", 0)
    assert n == 1
    with pytest.raises(ValueError, match="unmeshed"):
        voltage(broken)
    broken, n = coupon(tmp_path / "stub.kicad_pcb", None)
    assert n == 1
    with pytest.raises(ValueError, match="open_port"):
        voltage(broken)
    wide, n = coupon(tmp_path / "clean.kicad_pcb", 1)
    thin, m = coupon(tmp_path / "thin.kicad_pcb", 0.25)
    assert n == m == 0
    assert voltage(wide) == pytest.approx(4, abs=0.12)
    # Half-phase samples at both boundaries overcount the 0.25 mm rail.
    # Preserve this alias as a known limitation of whole-cell rasterization.
    assert voltage(thin) == pytest.approx(13.41666667)
    assert voltage(thin, 50, 0.25) == pytest.approx(16.1)
    for shift in (0.25, 0.5, 0.75):
        assert voltage(thin, 25, shift) == pytest.approx(16.05)
        assert voltage(thin, 25, shift) > 3.9 * voltage(wide)
    land = children(wide, "footprint")[0]
    child(land, "pad")[3] = sx.Symbol("custom")
    with pytest.raises(ValueError, match="pad_shape"):
        voltage(wide)


def test_native_sheetfem_coupon(tmp_path):
    from copperloop.sheetfem import field

    for width in (1, 0.25, 0.20):
        copper, n = coupon(tmp_path / ("coupon" + str(int(width * 100)) + ".kicad_pcb"), width)
        assert n == 0
        card = shapes.read(copper)
        for phase in (0.25, 0.5, 0.75):
            got = field.solve(card, "rail", ["J1.1", "J2.1"], 75, phase, False)
            assert got["mv"]["J1.1"] == pytest.approx(4 / width, abs=1e-6)
    interrupted, n = coupon(tmp_path / "no_copper.kicad_pcb", None)
    assert n == 1
    with pytest.raises(ValueError, match="unbound_contact"):
        field.solve(shapes.read(interrupted), "rail", ["J1.1", "J2.1"], 75, 0.5, False)
