"""Audit the archived native results against fixed independent fixture labels."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from shapely import LineString

from copperloop.evaluation import audit, grader_audit, open_map
from copperloop.evaluation.registry import registry
from copperloop.evaluation.session import compact
from copperloop.return_path.geometry import restore

DOC = Path("docs/evaluation/v093")


def test_reviewed_fixture_labels_and_map_measurements():
    data = json.loads((DOC / "audit.json").read_bytes())
    cases = grader_audit.load_cases()
    assert data["cases_sha256"] == sha256(compact(cases).encode()).hexdigest()
    old = json.loads((DOC.parent / "controls.json").read_bytes())["views"]
    views = json.loads((DOC / "controls.json").read_bytes())["views"]
    for row, case in zip(data["rows"], cases, strict=True):
        task = case["task"]
        assert row["id"] == case["id"] and task == row["task"]
        assert row["expected"] == case["expected"] and row["map"] == case.get("map")
        grade = row["grade"]
        spec = registry()[task]["spec"]
        audit.verify_grade(grade, spec)
        if grade.get("checks", {}).get("chain"):
            assert grade["points"] == audit.Route(waypoints=case["waypoints"]).path(spec["ends"])
        geometry = grader_audit.measure(grade, restore(old[task]["blocked"]), views[task])
        assert row["geometry"] == geometry
        assert grader_audit.compare(case, grade, geometry) == dict(
            verdict=row["verdict"], map_error=row["map_error"]
        )
    counts = grader_audit.summarize(data["rows"])
    assert data["counts"] == counts
    assert (counts["positives"], counts["negatives"], counts["map_labels"]) == (7, 12, 17)
    assert counts["merged_false_blocks"] == 5
    assert not any(
        counts[key] for key in ("false_accepts", "false_rejects", "wrong_reasons", "map_errors")
    )
    assert data["boards"]["H2"]["merged_ends_inside"] == [True, False]
    assert data["boards"]["H2"]["open_ends_inside"] == [False, False]


def test_real_intrusion_inside_terminal_pad_remains_blocked():
    data = json.loads((DOC / "audit.json").read_bytes())
    rows = {r["id"]: r for r in data["rows"]}
    assert rows["h2-shared-edge"]["geometry"] == dict(merged_overlap_mm=0.7375, open_intrusion_mm=0)
    view = json.loads((DOC / "controls.json").read_bytes())["views"]["H2"]
    mask = restore(view["brief"]["pads"])
    for side in ["left", "right"]:
        row = rows["h2-pad-" + side]
        grade = row["grade"]
        line = LineString(grade["points"])
        assert row["geometry"]["open_intrusion_mm"] > 0
        assert open_map.interior_length(line.difference(mask), view["blocked"]) == 0
        assert not grade["checks"]["drc"] and grade["metrics"]["gap_mm"] == 0


@pytest.mark.parametrize(
    ("expected", "outcome", "result"),
    [
        ("passed", "projection", "false_reject"),
        ("projection", "passed", "false_accept"),
        ("base_failed", "projection", "wrong_reason"),
        ("base_failed", "base_failed", "wrong_reason"),
    ],
)
def test_distinguish_misgrading_from_attribution(expected, outcome, result):
    case = dict(expected=expected, failed_checks=["drc"])
    grade = dict(outcome=outcome, passed=outcome == "passed", checks={"drc": True})
    assert grader_audit.compare(case, grade, None)["verdict"] == result


def test_reject_tampered_fixtures_and_prevent_overwrite(tmp_path, monkeypatch):
    cases = grader_audit.load_cases()
    wrong = tmp_path / "cases.json"
    wrong.write_text(json.dumps(cases + [cases[0]]))
    monkeypatch.setattr(grader_audit, "CASES", wrong)
    with pytest.raises(ValueError, match="duplicate fixture"):
        grader_audit.load_cases()
    with pytest.raises(ValueError, match="fresh"):
        grader_audit.run(wrong, tmp_path, None)


def test_failed_checks_preserved_even_if_map_claims_clear(tmp_path, monkeypatch):
    row = dict(verdict="match", map_error="missed_intrusion")
    monkeypatch.setattr(grader_audit, "audit", lambda cache: dict(rows=[row], counts={}))
    out = tmp_path / "failed.json"
    assert grader_audit.run(out, tmp_path, None) == 1
    assert json.loads(out.read_bytes())["rows"] == [row]
    check = tmp_path / "baseline.json"
    check.write_text("{}")
    with pytest.raises(ValueError, match="differs"):
        grader_audit.run(tmp_path / "next.json", tmp_path, check)
