"""Denominators, traceability and historical compatibility of offline diagnosis."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.evaluation import diagnostics, evidence

ROOT = Path(__file__).resolve().parents[1] / "docs"
H2 = ROOT / "evaluation/v1/h2.json"
CONTROLS = H2.with_name("controls.json")
STUDY = ROOT / "eco/study/summary.json"


def test_breakers_do_not_create_failed_submissions():
    result = evidence.build(H2)
    assert result["evidence"] == "offline_archive"
    assert result["sources"][0]["sha256"] == sha256(H2.read_bytes()).hexdigest()
    assert result["summary"]["control"]["observed"] == 12
    assert result["summary"]["model"] == dict(
        planned=48,
        observed=13,
        unrun=35,
        submitted=4,
        attempts=4,
        statuses={"passed": 4, "runtime_error": 9},
        terminal_reasons={"output_limit": 9, "passed": 4},
        outcomes={"passed": 4},
        omissions={"consecutive_model_failure": 35},
    )
    rows = result["entries"]
    assert len(rows) == 60
    assert rows[40]["source"] == "/rows/24"
    assert rows[40]["slot"] == 41
    for r in rows:
        if r["status"] == "unrun":
            assert r["submitted"] is r["source"] is r["usage"] is None
        elif r["status"] == "runtime_error":
            assert r["submitted"] is False and r["attempts"] == []
        else:
            action = r["actions"][r["attempts"][0]["action"] - 1]
            assert action["tool"] == "submit"
    assert sum(not r["actions"] and r["reason"] == "output_limit" for r in rows) == 5


def test_runtime_failure_needs_terminal_transport_evidence():
    log = dict(http=200, stop="max_tokens")
    assert diagnostics._interruption(dict(events=[{}], transport=[log])) == "runtime_unknown"
    assert diagnostics._interruption(dict(events=[], transport=[dict(http=429)])) == "http_error"
    assert diagnostics._interruption(dict(events=[])) == "runtime_unknown"


def test_gap_is_not_primary_when_base_gate_fails():
    report = evidence.build(CONTROLS)
    controls = report["summary"]["control"]
    assert controls["outcomes"] == dict(projection=9, base_failed=4, passed=23)
    assert report["summary"]["model"]["observed"] == 0
    examples = [e["attempts"][0] for e in report["entries"] if e["reason"] == "base_failed"]
    assert all(
        "drc" in e["failed_checks"] and e["metrics"]["gap_mm"] > e["gap_limit_mm"] for e in examples
    )


def test_eco_recovery_at_the_session_level():
    result = evidence.build(STUDY)
    s = result["summary"]
    assert [s[k] for k in ("sessions", "submissions", "graded", "build_failures")] == [
        144,
        288,
        200,
        88,
    ]
    assert s["statuses"] == dict(passed=113, stopped_early=4, budget_exhausted=27)
    assert s["first_pass"] == 50 and s["recovered"] == 63
    assert s["outcomes"]["repair_passed"] == 84 and s["outcomes"]["review_accepted"] == 29
    assert sum(s["outcomes"].values()) == 288
    assert sum(s["changes"].values()) == 144
    assert sum(v["sessions"] for v in result["recovery"].values()) == 94
    assert result["recovery"]["review_rejected"]["by_task"] == {"E09": 15}
    assert result["recovery"]["review_rejected"]["recovered"] == 9
    assert s["outcomes"]["multiple_checks"] == 34
    rows = result["entries"]
    assert all(len(r["attempts"]) == 2 for r in rows if r["status"] == "stopped_early")
    sample = next(r for r in rows if (r["task"], r["arm"], r["repeat"]) == ("E09", "both", 1))
    a, b, c = sample["attempts"]
    assert a["failed_checks"] == ["conflict"] and a["outcome"] == "review_rejected"
    assert b["measurements"] is b["failed_checks"] is None and b["change"] == "to_edit"
    assert c["change"] == "edit" and c["outcome"] == "repair_passed" and sample["recovered"]
    assert result["tasks"]["E09"]["geometry"]["nets"]["Net-(D1-A)"]["gap_mm"] == 0
    assert all(
        set(a["feedback"]) == {"passed", "remaining"}
        for r in rows
        if r["arm"] == "base"
        for a in r["attempts"]
    )


def test_matched_contrast_uses_task_repeat_and_skill():
    data = evidence.build(STUDY)
    rows = data["entries"]
    contrast = data["feedback_contrast"]
    assert contrast["pooled"] == dict(
        pairs=72, wins=17, losses=4, ties=51, first_pp=-2.778, final_pp=18.056
    )
    assert {k: v["final_pp"] for k, v in contrast["excluding_project"].items()} == {
        "flight": 18.75,
        "orbit": 12.5,
        "rp2040": 20.833,
    }
    assert {p[k] for p in contrast["matches"] for k in ["basic", "detailed"]} == {
        r["source"] for r in rows
    }
    for p in contrast["matches"]:
        first, second = (rows[int(p[k].split("/")[-1])] for k in ("basic", "detailed"))
        assert first["task"] == second["task"] == p["task"]
        assert first["repeat"] == second["repeat"] == p["repeat"]
        assert (first["arm"], second["arm"]) == (
            ("skill", "both") if p["skill"] else ("base", "feedback")
        )


@pytest.mark.parametrize(
    ("file", "edit"),
    [
        (H2, lambda d: d["coverage"]["overview"].update(observed=60)),
        (H2, lambda d: d["rows"].pop()),
        (STUDY, lambda d: d["rows"][0]["replies"][0].update(remaining=3)),
        (STUDY, lambda d: d["rows"][0].update(repeat=4)),
    ],
)
def test_invalid_archive_stays_out_of_reports(tmp_path, file, edit):
    data = json.loads(file.read_bytes())
    edit(data)
    path = tmp_path / "input.json"
    path.write_text(json.dumps(data))
    assert main(["eval", "diagnose", str(path), "--out", str(tmp_path / "dest")]) == 2
    assert not (tmp_path / "dest").exists()


@pytest.mark.parametrize(
    "raw",
    [
        '{"a":0,"a":1}',
        '{"a":NaN}',
        "null",
        '{"kicad":"10","plan":[]}',
        '{"protocol":"unknown","kicad":"10"}',
    ],
)
def test_malformed_inputs(tmp_path, raw):
    path = tmp_path / "bad.json"
    path.write_text(raw)
    with pytest.raises(ValueError):
        evidence.build(path)


def test_cli_data_is_standalone_and_repeatable(tmp_path, capsys):
    first = tmp_path / "one"
    path = tmp_path / "source.json"
    data = json.loads(STUDY.read_bytes())
    data["kicad"] = "</script><script>alert(1)</script>"
    path.write_text(json.dumps(data))
    args = ["eval", "diagnose", str(path), "--out"]
    assert main([*args, str(first)]) == 0
    assert json.loads(capsys.readouterr().out)["sessions"] == 144
    assert main([*args, str(first)]) == 2
    second = tmp_path / "two"
    assert main([*args, str(second)]) == 0
    for filename in ("evidence.json", "index.html"):
        assert (first / filename).read_bytes() == (second / filename).read_bytes()
    text = (first / "index.html").read_text()
    assert "__EVIDENCE_JSON__" not in text and data["kicad"] not in text
    embedded = text.split('id="evidence" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(embedded) == json.loads((first / "evidence.json").read_bytes())


def test_retroactive_screen_does_not_leak_into_feedback():
    result = evidence.build(STUDY)
    submissions = result["screening"]["submissions"]
    unique = result["screening"]["distinct_decisions"]
    assert len(submissions["missed_sources"]) == 19
    assert len(unique["missed_sources"]) == 4
    assert not unique["wrong_block_sources"]
    assert {k: v for k, v in submissions.items() if not k.endswith("_sources")} == dict(
        n=288,
        flagged_failure=156,
        flagged_pass=0,
        missed_failure=19,
        clear_pass=113,
        missed_outcomes={"locality": 16, "multiple_checks": 1, "route_geometry": 2},
    )
    assert (
        unique["n"],
        unique["flagged_failure"],
        unique["missed_failure"],
        unique["clear_pass"],
    ) == (72, 50, 4, 18)
    for e in result["entries"]:
        for a in e["attempts"]:
            assert "retrospective_conflicts" not in a["feedback"]
            if a["outcome"] == "review_rejected":
                assert a["retrospective_conflicts"] == {"Net-(D1-A)": ["unsupported_review"]}
    assert {
        r["task"]
        for r in result["entries"]
        if any(
            a["outcome"] == "locality" and not a["retrospective_conflicts"] for a in r["attempts"]
        )
    } == {"E01"}


def test_screen_records_a_wrong_block_without_relabelling_the_grade(monkeypatch):
    from copperloop.eco import preflight

    monkeypatch.setattr(preflight, "conflicts", lambda *_: {"net": ["no_contact"]})
    result = evidence.build(STUDY)
    assert result["screening"]["submissions"]["flagged_pass"] == 113
    assert result["summary"]["accepted"] == 113
