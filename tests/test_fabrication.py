from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.comparison.plan import read
from copperloop.fabrication import audit, export, geometry

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation/v30/controls"


def test_fresh_artwork_and_measured_failures():
    assert main(["fabrication", "check", str(BASE)]) == 0
    result = audit.check(BASE)
    assert result["plotted"] == result["graph_measured"] == 44
    assert result["status"]["invalid_artifact"] == 1
    assert result["passed"] == result["drc_clean"] == 36
    assert result["opens"] == 7 and result["merged"] == 1
    assert result["disagreements"] == []
    assert result["mutations"]["bridge"]["graph"]["merged"] == [["GND", "VIN"]]
    assert result["mutations"]["missing_drill"]["graph"] is None
    assert result["mutations"]["annotation"]["status"] == "pass"
    assert result["mutations"]["unsupported"]["status"] == "unsupported"


def test_reject_changed_drawings_before_connectivity():
    archive = read(BASE / "plots.json")
    row = archive["trials"][0]["record"]
    row["plots"]["F_Cu"] += "\n"
    with pytest.raises(ValueError, match="Modified plot"):
        audit.summarize(archive)
    archive["trials"].reverse()
    with pytest.raises(ValueError, match="Changed design cohort"):
        audit.summarize(archive)


@pytest.mark.parametrize(
    "command", ["%MOIN*%", "%LPC*%", "%LRY*%", "G02*", "X0Y0D04*", "D87*", "M02*"]
)
def test_unsupported_gerber_must_not_be_ignored(command):
    plots = read(BASE / "plots.json")["trials"][0]["record"]["plots"]
    text = plots["F_Cu"].replace("M02*", command + "\nM02*")
    with pytest.raises(ValueError):
        geometry.parse("F_Cu", text)


def test_crossing_opposite_sides_does_not_join_copper():
    pins = {
        "A": ((0, 0), "X"),
        "B": ((4000000, 4000000), "X"),
        "C": ((0, 4000000), "Y"),
        "D": ((4000000, 0), "Y"),
    }
    lands = [(point, geometry.LAND) for point, _ in pins.values()]
    segments = [geometry.segment(pins[a][0], pins[b][0], geometry.TRACE) for a, b in ("AB", "CD")]
    layers = {"F_Cu": (lands, [segments[0]]), "B_Cu": (lands, [segments[1]])}
    result = geometry.connectivity(layers, pins)
    assert result["groups"] == [["A", "B"], ["C", "D"]] and result["merged"] == []
    same = {"F_Cu": (lands, segments), "B_Cu": (lands, [])}
    assert geometry.connectivity(same, pins)["merged"] == [["X", "Y"]]


def test_missing_mask_and_wrong_drill_block_distinct_gates():
    item = read(BASE / "plots.json")["trials"][-1]["record"]
    design = export.expected("P01", export.decode("P01", item["input"].encode()))
    plots = deepcopy(item["plots"])
    plots["PTH-drl"] = plots["PTH-drl"].replace("C,0.900000", "C,1.100000")
    changed = geometry.inspect(design, plots)
    assert changed["gates"]["drill"] is False
    assert changed["gates"]["connections"] is None and changed["graph"] is None
    plots.pop("F_Mask")
    with pytest.raises(ValueError, match="Wrong set"):
        geometry.inspect(design, plots)
