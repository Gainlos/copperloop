import copy
from pathlib import Path

import pytest

from copperloop.veloboard import runner as r

ROOT = Path("docs/evaluation/v97")


@pytest.fixture(scope="module")
def frozen():
    return r.load(ROOT)


def test_archive(frozen):
    doc, items = frozen
    result = r.summary(doc)
    assert len(items) == 60 and items["J2"]["nets"] == ["V12", "V5", "GND"]
    assert [items[f"TP{i}"]["nets"][0] for i in range(1, 7)] == list(r.parts.PROBES)
    assert result["routes"]["guard"]["missing_mm"] == 0
    assert result["routes"]["baseline"]["missing_mm"] == pytest.approx(5.178462)
    assert all(row["cuts"] == [2, 2] for row in result["routes"].values())
    assert all(len(rows) == 11 for rows in doc["negative"].values())
    assert doc["driver"] == r.digest(Path("ci/veloboard.py").read_bytes())


@pytest.mark.parametrize(
    "key,value",
    [
        ("refilled", False),
        ("errors", ["edge"]),
        ("opens", 1),
        ("parity", 1),
        ("excellon", 0),
        ("components", 59),
        ("connections", 139),
        ("pinout", ""),
        ("version", "10.0.8"),
        ("gerbers", []),
        ("erc", {"error": {"fail": 1}}),
        ("drc", {"error": {"fail": 1}}),
    ],
)
def test_native(frozen, key, value):
    doc, items = frozen
    reports = copy.deepcopy(doc["arms"]["guard"]["live"]["reports"])
    reports[0][key] = value
    with pytest.raises(ValueError):
        r.native_gate(reports, items)


@pytest.mark.parametrize(
    "field", ("placement", "claim", "open", "swap", "length", "gap", "crossing")
)
def test_mismatched_pairs(frozen, field):
    doc, items = frozen
    rows = copy.deepcopy(doc["arms"])
    right = rows["guard"]
    p = right["geometry"]["projection"]["SW"]
    if field == "placement":
        right["routing"]["placement"] = "other"
    if field == "claim":
        right["catalog"]["rows"].clear()
    if field == "open":
        right["cut"]["reports"][1]["opens"] = 0
    if field == "swap":
        right["live"]["files"]["board.kicad_sch"] = "other"
    if field == "length":
        p["length_mm"] += 1
    if field == "gap":
        p["gap_mm"] = 0.03
    if field == "crossing":
        p["crossings"] = {"PG": [[1, 2]]}
    with pytest.raises(ValueError):
        r.gate(rows, items)
