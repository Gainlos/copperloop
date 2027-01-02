"""Independent audit, provenance, mutation controls and a real local trace repair."""

import shutil
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, parse
from copperloop.engineering import review
from copperloop.expansion import runner
from copperloop.intervention import audit, drafts, native, report, session
from copperloop.repair import repair
from copperloop.revision import core

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v40"


@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="requires KiCad 10")
def test_native_locally_bridge_without_overwriting_bend(tmp_path):
    kit = tmp_path / "P01"
    runner.export(kit)
    base = tmp_path / "clean"
    review.propose(kit, base)
    first = drafts.stress("P01", "missing", review.files(base))
    start = tmp_path / "first"
    core._write_snapshot(start, first)
    folder = tmp_path / "result"
    attempt = repair(kit, start, folder)
    assert attempt["status"] == "proposed" and attempt["method"] == "bridge_open"
    assert attempt["issues"] == ["opens"] and attempt["after"]["status"] == "clean"
    candidate = review.files(folder / "candidate")
    assert drafts.retained("P01", first, candidate)
    assert not drafts.retained("P01", first, review.files(base))
    assert review.files(start) == first
    receipt = session.approve(kit, start, folder / "candidate")
    assert receipt["decision"] == "adopted" and receipt["restore_seconds"] is not None
    assert receipt["selected_project"] == attempt["checked_project_sha256"]
    with pytest.raises(ValueError, match="output_exists"):
        repair(kit, start, folder)


def data():
    return parse((ROOT / "closure.json").read_bytes())


@pytest.mark.parametrize(
    "target",
    (
        "task",
        "order",
        "duration",
        "candidate",
        "closure",
        "revert",
        "decision",
        "arm",
        "first",
        "project",
    ),
)
def test_trial_record_drift(target):
    closed = data()
    t = closed["trials"]["P01/open"]
    r = t["diagnostic"]
    action = t["arms"]["local"]
    if target == "task":
        r["task"] = "K01"
    if target == "order":
        closed["inputs"]["drafts"]["P01/open"] = "0" * 64
    if target == "duration":
        t["local_seconds"] = -1
    if target == "candidate":
        r["candidate_sha256"] = None
    if target == "closure":
        closed["protocol"] = "9" * 64
    if target == "revert":
        action["receipt"]["restore_seconds"] = None
    if target == "decision":
        action["receipt"]["selected_project"] = "a" * 64
    if target == "arm":
        t["arms"].pop("replace")
    if target == "first":
        action["receipt"]["before"]["issues"] = []
    if target == "project":
        r["checked_project_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        native.validate(ROOT, closed)


@pytest.mark.parametrize("target", ("engine", "drop", "body"))
def test_reject_mixed_grades(target):
    readings = parse((ROOT / "measurements.json").read_bytes())
    key = next(k for k in readings["records"] if k.startswith("P01/"))
    if target == "engine":
        readings["engines"]["kicad"] = "9"
    elif target == "drop":
        readings["records"].pop(key)
    else:
        readings["records"][key]["data"]["input"] += " "
    with pytest.raises(ValueError):
        audit.calculate(ROOT, data(), readings)


def test_changed_cells_independent_of_csv_order_and_line_endings():
    table = {"bom.csv": b"project,reference,sku,quantity\nL01,D910,A,200\nL02,D910,B,200\n"}
    candidate = {
        "bom.csv": b"project,reference,sku,quantity\r\nL02,D910,B,200\r\nL01,D910,C,200\r\n"
    }
    assert audit.changed_cells(table, candidate) == ["bom.csv/L01.sku"]


def test_report_keeps_dynamic_data_inert(tmp_path):
    path = tmp_path / "out.html"
    malicious = dict(rows=[dict(draft="</script><img onerror=alert(1)>")])
    report.render(malicious, path)
    assert "<img onerror" not in path.read_text()
    with pytest.raises(FileExistsError):
        report.render(malicious, path)


def test_effect_for_unknown_or_reformatted():
    assert audit.compare_files("P01", None, {}) is None
    a = {"patch.json": canonical(dict(tracks=[{"x": 1}]))}
    b = {"patch.json": canonical(dict(tracks=[{"x": 1}, {"x": 2}]))}
    assert audit.compare_files("P01", a, b) == dict(
        retained=True, changed=["tracks"], identical=False
    )
    assert not audit.compare_files("P01", b, a)["retained"]


def test_verdict_order_is_not_evidence_but_multiplicity_is():
    a = dict(failed=["L03/on", "L01/on"], passed=False, measurements=12)
    b = a | dict(failed=list(reversed(a["failed"])))
    native.compare_verdict(a, b)
    for wrong in (
        dict(failed=["L03/on"]),
        dict(failed=a["failed"] + ["L03/on"]),
        dict(failed=["L03/on", "L02/on"]),
        dict(measurements=11),
        dict(passed=True),
    ):
        with pytest.raises(ValueError, match="lot_verdict_drift"):
            native.compare_verdict(a | wrong, b)


def test_interrupted_lot_order_can_be_replayed():
    affected = parse((ROOT / "incident.json").read_bytes())
    result = audit.replay_in_csv_order(affected["readback"])
    assert result["failed"] == affected["replay_order"] != affected["original_order"]
    native.compare_verdict(result, dict(result, failed=affected["original_order"]))
    assert not result["passed"]
