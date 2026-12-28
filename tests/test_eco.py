import json
import shutil
from pathlib import Path

import pytest
from sexpdata import loads

from copperloop.board import child
from copperloop.cli import main
from copperloop.eco.dataset import ORDERS
from copperloop.eco.report import audit
from copperloop.eco.runner import stabilize_properties
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def evidence():
    return json.loads((DOC / "summary.json").read_bytes())


def test_offline_report(tmp_path):
    data = evidence()
    assert list(data["orders"]) == list(ORDERS)
    stats = audit(data)
    assert stats == json.loads((DOC / "statistics.json").read_bytes())
    assert stats["reroute"]["clean_failed"] == 5
    assert main(["eco", "report", str(DOC / "summary.json"), "--out", str(tmp_path)]) == 0
    html = next(tmp_path.glob("bench-*/index.html")).read_text()
    assert "__DATA__" not in html and "Net-(D1-K)" in html
    by_key = {(r["case"], r["mode"]): r for r in data["rows"]}
    a, b, c = [by_key[k, "reroute"] for k in ("E01", "E02", "E03")]
    for row in (a, b, c):
        for route in row["routes"].values():
            route["segments"].sort()
    assert a["routes"] == b["routes"] == c["routes"]
    assert not a["checks"]["locality"] and b["passed"] and not c["checks"]["locks"]
    assert {r["case"] for r in data["rows"] if r["review"]} == {"E04", "E07"}
    assert by_key["E09", "selective"]["passed"]


@pytest.mark.parametrize("field", ["case", "score", "outside_mm2", "unconnected", "passed"])
def test_bad_archive(field):
    data = evidence()
    data["rows"][2][field] = 1 if field != "outside_mm2" else 0
    with pytest.raises(ValueError):
        audit(data)


def test_property_ids():
    board = loads('(kicad_pcb (footprint "f" (uuid "part") (property "p" "v" (uuid "imported"))))')
    prop = child(child(board, "footprint"), "property")
    assert not stabilize_properties(board, b"imported")
    assert stabilize_properties(board, b"")
    new = child(prop, "uuid")[1]
    assert new != "imported"
    stabilize_properties(board, b"")
    assert child(prop, "uuid")[1] == new


def test_independent_submission(tmp_path):
    from copperloop.eco.runner import calibrate

    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / "orbit" / PLACEMENT_SOURCES["orbit"]["commit"]).exists()
    ):
        pytest.skip("Requires KiCad 10 and the pinned ORBIT source")
    calibrate("E01", tmp_path, DEFAULT_CACHE)
    for mode, rc in [("selective", 0), ("reroute", 1)]:
        path = tmp_path / "E01" / mode / "after.kicad_pcb"
        content = path.read_bytes()
        assert (
            main(["eco", "grade", "--case", "E01", "--board", str(path), "--out", str(tmp_path)])
            == rc
        )
        assert content == path.read_bytes()
    path = tmp_path / "E01" / "before.kicad_pcb"
    for name, rc in [("Net-(D1-K)", 0), ("Net-(D1-A)", 1)]:
        assert (
            main(
                [
                    "eco",
                    "grade",
                    "--case",
                    "E04",
                    "--board",
                    str(path),
                    "--review",
                    name,
                    "--out",
                    str(tmp_path),
                ]
            )
            == rc
        )


def test_published_orders_are_standalone():
    orders = evidence()["orders"]
    assert {p.stem for p in (DOC / "orders").glob("*.json")} == set(ORDERS)
    for key, order in ORDERS.items():
        brief = json.loads((DOC / "orders" / f"{key}.json").read_bytes())
        assert brief == order.public() == orders[key]
        assert not {"routes", "checks", "review", "score", "mode"} & brief.keys()


def test_score_uses_physical_overlap_not_segment_ids():
    from copperloop.eco.verifier import lengths, quality

    single = [[[0, 0], [2, 0]]]
    split = [[[2, 0], [1, 0]], [[0, 0], [1, 0]]]
    assert quality({"one": lengths(single, split)}) == 100
    detour = [[[0, 0], [0, 1]], [[0, 1], [2, 1]], [[2, 1], [2, 0]]]
    assert quality({"one": lengths(single, detour)}) == 85


@pytest.mark.parametrize("field", ["retained_mm", "segments"])
def test_recheck_logged_centerlines(field):
    data = evidence()
    route = next(iter(data["rows"][3]["routes"].values()))
    if field == "segments":
        route[field].clear()
    else:
        route[field] += 1
    with pytest.raises(ValueError, match="centerlines"):
        audit(data)
