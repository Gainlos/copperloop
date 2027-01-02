"""Exercise only the public v51 archive and synthetic presentation mutations."""

import json
import re
from pathlib import Path

import pytest

from copperloop.fieldwork import archive, report

FOLDER = Path(__file__).resolve().parents[1] / "docs/evaluation/v51"


def _series(page):
    found = re.search(r'<script id="series" type="application/json">(.*?)</script>', page, re.S)
    return json.loads(found[1])


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    path = tmp_path_factory.mktemp("window") / "nested" / "results.html"
    report.render(FOLDER, path)
    return path.read_text(encoding="utf-8")


def test_costs_and_boundaries_are_distinct_from_deliveries(page):
    doc = _series(page)
    assert doc["totals"] == dict(
        orders=4,
        projects=3,
        attempts=12,
        submitted=10,
        passes=6,
        identical=False,
        queries=114,
        peak_frame=30790,
        model_calls=0,
    )
    attempts = [r for job in doc["jobs"] for r in job["attempts"]]
    assert sum(r["queries"] for r in attempts) == 114
    assert sum(r["submitted"] for r in attempts) == 10
    assert sum(r["status"] == "pass" for r in attempts) == 6
    for r in attempts:
        if r["status"] == "disputed":
            continue
        assert r["queries"] == len(r["calls"]) <= 32
        assert r["steps"] == sum(r["work"].values()) <= 131072
        assert r["pairs"] == 289
        assert r["calls"][0]["name"] == "brief"
        assert all(0 < q["size"] <= 32768 for q in r["calls"])
        assert all(0 < w["radius"] <= 14 for w in r["windows"])
        assert all(w["center"] == [0.0, 0.0] for w in r["windows"])


def test_overlay_shows_baseline_target_and_excludes_no_submission(page):
    doc = _series(page)
    cases = {job["key"]: job for job in doc["jobs"]}
    reasons = []
    for job in cases.values():
        full, masked, forbidden = job["attempts"]
        assert job["blocked"] and full["status"] == "pass"
        left, top, right, bottom = forbidden["bounds"]
        assert right - left == pytest.approx(1.2) and bottom - top == pytest.approx(1.2)
        assert full["cells"][0]["probe"] == pytest.approx([(left + right) / 2, (top + bottom) / 2])
        assert (masked["status"] == "physical_failure") == bool(job["changed"])
        if forbidden["status"] == "declined":
            reasons.append(forbidden["reason"])
            assert not forbidden["cells"] and not forbidden["moves"]
            assert forbidden["inspection"]["region"] is None and job["moved"] is None
        else:
            assert forbidden["status"] == "pass" and forbidden["moves"][0] > 0
            assert job["moved"] and forbidden["inspection"]["region"] > 1e-7
    assert sorted(reasons) == ["channel_conflict", "no_layout"]
    full, masked, extra = cases["CTL01-cc"]["attempts"]
    assert [r["queries"] for r in (full, masked, extra)] == [9, 4, 16]
    assert [w["radius"] for w in extra["windows"]] == [11.5, 14]
    assert extra["moves"][1] == 0.0 and full["moves"] == [0.0, 0.0]
    assert masked["inspection"]["errors"]["drc"] == 21
    assert masked["inspection"]["added"]["shorting_items"] == 6


def test_disputed_record_cannot_silently_use_the_first_proposal(page):
    disputed = [
        r for job in _series(page)["jobs"] for r in job["attempts"] if r["status"] == "disputed"
    ]
    assert len(disputed) == 1
    item = disputed[0]
    assert item["submitted"] and item["queries"] == 4
    assert item["observed"] == ["physical_failure"] * 2
    assert not item["cells"] and not item["moves"] and not item["inspection"]
    assert item["lead_mm"] is None and item["vias"] is None


def test_single_file_private_payload_and_no_active_markup_in_data(page):
    assert "default-src 'none'" in page
    for source in (report._CSS, report._JS):
        assert report._sha(source) in page
    assert not re.search(r"(?:src|href)\s*=|url\(|fetch\(|innerHTML|@import", page, re.I)
    assert not re.search(r"[0-9a-f]{64}", page)
    assert not any(
        k in page for k in ("filled_polygon", "kicad_pcb", "kicad_sch", "Net-(", "/VBUS")
    )
    assert not any(
        k in json.dumps(_series(page)) for k in ('"response"', '"args"', '"features"', '"trace"')
    )
    data = dict(test="</script> & <a href='file:///x'>unsafe</a>")
    output = report._page(data)
    assert _series(output) == data and output.count("</script>") == 2 and "<a href=" not in output


def test_tampered_archive_stops_before_data_read(monkeypatch, tmp_path):
    def reject(src):
        assert src == FOLDER
        raise ValueError("archive_lock")

    def never(*a):
        pytest.fail("read after failed check")

    monkeypatch.setattr(archive, "load", reject)
    monkeypatch.setattr(report, "_payload", never)
    output = tmp_path / "hidden" / "report.html"
    with pytest.raises(ValueError, match="archive_lock"):
        report.render(FOLDER, output)
    assert not output.parent.exists()


def test_existing_output_is_protected(monkeypatch, tmp_path):
    output = tmp_path / "result.html"
    output.write_text("original")
    monkeypatch.setattr(archive, "load", lambda _: {})
    monkeypatch.setattr(report, "_payload", lambda *_: {})
    (tmp_path / "measurements.json").write_text("{}")
    with pytest.raises(FileExistsError):
        report.render(tmp_path, output)
    assert output.read_text() == "original"
