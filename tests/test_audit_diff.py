"""Mutation and drift checks for an independently labeled, order-free audit."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.evaluation import audit_diff, grader_audit

SOURCE = Path(__file__).resolve().parents[1] / "docs/evaluation/v093/audit.json"


def fixture():
    return json.loads(SOURCE.read_bytes())


def case(data, key):
    return next(row for row in data["rows"] if row["id"] == key)


def refresh(data):
    cases = {c["id"]: c for c in grader_audit.load_cases()}
    for row in data["rows"]:
        row.update(grader_audit.compare(cases[row["id"]], row["grade"], row["geometry"]))
    data["counts"] = grader_audit.summarize(data["rows"])


def test_order_independent_and_fault_coverage():
    a = fixture()
    b = deepcopy(a)
    b["rows"].reverse()
    report = audit_diff.compare(a, b)
    s = report["summary"]
    assert s["cases"] == 19 and not s["changed"] and not s["policy_disagreements"]
    assert report["entries"][0]["after"]["source"] == "/rows/18"
    assert {k: len(v) for k, v in report["probes"].items()} == dict(
        ignore_gap=4, zero_gap=2, ignore_drc=3, merged_as_gate=3, generic_failure=4
    )
    assert all(x["verdict"] == "wrong_reason" for x in report["probes"]["generic_failure"])
    assert {x["id"] for x in report["probes"]["merged_as_gate"]} == {
        "h2-shared-edge",
        "h2-offset-north",
        "h2-offset-south",
    }
    assert a == fixture()


def test_opposite_flips_do_not_cancel_and_fault_axes_stay_separate(tmp_path, capsys):
    candidate = fixture()
    case(candidate, "h2-start-projection")["grade"].update(passed=True, outcome="passed")
    case(candidate, "h1-witness-pass")["grade"].update(passed=False, outcome="projection")
    case(candidate, "h2-solver-projection")["grade"]["outcome"] = "base_failed"
    case(candidate, "h2-offset-south")["geometry"]["open_intrusion_mm"] = 0.25
    refresh(candidate)
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(candidate))
    out = tmp_path / "result"
    assert main(["eval", "audit-diff", str(SOURCE), str(path), "--out", str(out)]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["changed"] == 4 and summary["acceptance_flips"] == 2
    assert summary["map_changes"] == summary["attribution_only"] == 1
    assert summary["policy_disagreements"] == 3
    assert all(
        summary["after"][key] == 1
        for key in ("false_accepts", "false_rejects", "wrong_reasons", "map_errors")
    )
    rows = json.loads((out / "evidence.json").read_bytes())["entries"]
    assert next(r["changes"] for r in rows if r["id"] == "h2-offset-south") == ["map"]
    assert (out / "index.html").is_file()


def test_measurement_drift_even_with_unchanged_verdict():
    data = fixture()
    row = case(data, "h2-start-projection")
    row["grade"]["metrics"]["gap_mm"] = 0.45
    report = audit_diff.compare(fixture(), data)
    assert report["summary"]["changed"] == 1 and not report["summary"]["acceptance_flips"]
    assert next(r["changes"] for r in report["entries"] if r["id"] == row["id"]) == ["measurements"]


@pytest.mark.parametrize(
    "break_it",
    [
        lambda d: d.update(cases_sha256="0" * 64),
        lambda d: d["rows"].pop(),
        lambda d: d["rows"].append(d["rows"][0]),
        lambda d: d["rows"][0].update(expected="projection"),
        lambda d: d["rows"][0]["grade"]["points"][0].__setitem__(0, 0),
        lambda d: d["rows"][0].update(verdict="false_accept"),
        lambda d: d["rows"][0]["grade"]["metrics"].update(gap_mm=-1),
        lambda d: d["counts"].update(cases=17),
        lambda d: d["rows"][0]["grade"]["checks"].pop("angles"),
        lambda d: d["rows"][0]["grade"]["metrics"].update(bends=101),
        lambda d: d["rows"][0]["grade"].update(errors=2),
        lambda d: d["counts"].update(false_accepts=False),
        lambda d: d["boards"]["H1"].update(project="other"),
        lambda d: d["boards"]["H1"].update(blocked_polygons=100),
        lambda d: d.update(kicad="9.0.0"),
    ],
)
def test_rejects_noncomparable_inputs(break_it):
    other = fixture()
    break_it(other)
    with pytest.raises(ValueError):
        audit_diff.compare(fixture(), other)


def test_audit_exit_codes(tmp_path, capsys):
    args = ["eval", "audit-diff", str(SOURCE), str(SOURCE), "--out", str(tmp_path / "output")]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["changed"] == 0
    assert main(args) == 2
