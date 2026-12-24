"""Small KiCad 10 syntax fixture for unit tests that do not call KiCad."""

import pytest

HEADER = """(kicad_pcb (version 20260206)
(gr_rect (start 0 0) (end 12 12) (layer "Edge.Cuts"))
(footprint "pin" (pad "1" thru_hole circle (net "GND")))
"""
POINTS = "(pts (xy 1 1) (xy 11 1) (xy 11 11) (xy 1 11))"


@pytest.fixture
def bare(tmp_path):
    path = tmp_path / "before.kicad_pcb"
    path.write_text(HEADER + ")")
    return path


@pytest.fixture
def filled(tmp_path):
    path = tmp_path / "filled.kicad_pcb"
    path.write_text(
        HEADER
        + f"""
    (zone (net "GND") (layer "F.Cu") (connect_pads yes (clearance 0.3))
      (polygon {POINTS}) (filled_polygon (layer "F.Cu") {POINTS})))
    """
    )
    return path


@pytest.fixture
def fake_kicad(monkeypatch):
    """Model only KiCad's refill on the 12 mm unit board. Grade real polygons."""

    def refill(path):
        content = path.read_text()
        layer = "F.Cu" if '(layer "F.Cu")' in content else "B.Cu"
        right = 7 if layer == "F.Cu" else 11
        face = f'(filled_polygon (layer "{layer}") (pts (xy 1 1)(xy {right} 1)(xy {right} 11)(xy 1 11)))'
        path.write_text(content.replace("(polygon ", face + "\n(polygon "))
        return {"violations": [], "unconnected_items": []}

    monkeypatch.setattr("copperloop.experiment.refill", refill)
