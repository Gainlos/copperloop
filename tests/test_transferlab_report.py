"""The report presents archive-backed facts without bundling any real board."""

import json
import re
from pathlib import Path

import pytest

from copperloop.transferlab import report

FOLDER = Path(__file__).resolve().parents[1] / "docs/evaluation/v47"


def _data(page):
    content = re.search(r'<script id="evidence" type="application/json">(.*?)</script>', page, re.S)
    return json.loads(content[1])


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    out = tmp_path_factory.mktemp("report") / "nested" / "calibration.html"
    report.render(FOLDER, out)
    return out.read_text(encoding="utf-8")


def test_three_calibrations_and_raw_versus_contact_comparison(page):
    data = _data(page)
    one, two, three = data["phases"]
    assert [r["totals"]["validated_controls"] for r in data["phases"]] == [8, 21, 23]
    assert [r["totals"]["participant_pass"] for r in data["phases"]] == [0, 4, 4]
    assert len(one["drift"]) == 19 and all(x["saved"] for x in one["drift"])
    assert len(two["drift"]) == 2 and all(x["diagnostics"] for x in two["drift"])
    assert len(three["drift"]) == 3 and all(not x["saved"] for x in three["drift"])
    assert not three["totals"]["identical"] and three["totals"]["equivalent"]
    assert three["totals"]["strict_controls"] == 20
    assert sum(not r["same"] for r in data["contacts"]) == 3
    for r in data["contacts"]:
        before, after = r["endpoints"]
        assert r["same"] == (before == after) == (r["first"] == r["second"])
        assert all(re.fullmatch(r"[A-D]–[A-D]", s) for s in (before, after))


def test_records_separate_participants_controls_and_outage(page):
    rows = _data(page)["cases"]
    assert len({(x["job"], x["kind"]) for x in rows}) == len(rows) == 27
    assert sum(r["controls"][-1] is True for r in rows) == 23
    assert sum(r["controls"][-1] is None for r in rows) == 4
    assert [r["kind"] for r in rows if r["states"][-1] == "unresolved"] == ["outage"]
    (plane,) = [r for r in rows if r["kind"] == "plane"]
    assert plane["damage"][0]["xor"] == pytest.approx(0.0900520981)
    assert plane["states"][-1] == "physical_failure" and plane["controls"][-1]
    assert {v["gate"] for x in rows for v in x["bad"]} >= {"ch0.settling", "cc.spread", "ch0.short"}


def test_numeric_views_reflect_actual_proposed_cells(page):
    jobs = _data(page)["jobs"]
    assert len(jobs) == 4
    assert [j["used"] for j in jobs] == [30798, 318, 6771, 26569]
    assert [j["feasible"] for j in jobs] == [17, 17, 8, 8]
    assert [j["spice"]["count"] for j in jobs] == [22, 22, 10, 10]
    for j in jobs:
        assert j["used"] == sum(j["work"].values()) <= j["budget"]
        assert j["pairs"] == 289
        for c in j["cells"]:
            assert (c["series_k"], c["shunt_k"]) == (
                (220, 1200) if j["key"].endswith("-cc") else (270, 560)
            )
        assert j["added"].get("via", 0) == sum(c["via"] for c in j["cells"])
        assert all(g["status"] == "passed" for g in j["gates"].values())


def test_no_raw_ic_board_identifiers_or_network_execution(page):
    assert "default-src 'none'" in page
    assert report._hash(report._JS) in page and report._hash(report._CSS) in page
    assert "innerHTML" not in page and "fetch(" not in page and ".textContent" in page
    assert not re.search(r"(?:src|href)\s*=|@import|url\(", page, re.I)
    assert not re.search(r"\b[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}\b", page, re.I)
    for raw in ("kicad_pcb", "kicad_sch", "filled_polygon", "ordered_endpoints", "old_pads"):
        assert raw not in page


def test_script_closing_sequence_in_data_is_inert():
    payload = {"test": "</script><img src=file:///private>&你好"}
    html = report._document(payload)
    assert _data(html) == payload
    assert html.count("</script>") == 2 and "<img" not in html


def test_archive_check_precedes_reads_and_destination_creation(monkeypatch, tmp_path):
    def reject(folder):
        assert folder == FOLDER
        raise ValueError("archive_lock")

    monkeypatch.setattr(report.archive, "load", reject)
    monkeypatch.setattr(report, "_read", lambda *_: pytest.fail("read before verification"))
    dest = tmp_path / "nested" / "report.html"
    with pytest.raises(ValueError, match="archive_lock"):
        report.render(FOLDER, dest)
    assert not dest.parent.exists()


def test_existing_file_is_never_overwritten(tmp_path, monkeypatch):
    dest = tmp_path / "keep"
    dest.write_text("original")
    monkeypatch.setattr(report.archive, "load", lambda *_: {})
    monkeypatch.setattr(report, "_payload", lambda *_: {})
    with pytest.raises(FileExistsError):
        report.render(FOLDER, dest)
    assert dest.read_text() == "original"
