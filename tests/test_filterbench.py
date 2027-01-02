"""Scope, coverage, failure cases and consistency of the offline qualification."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.engineering import review
from copperloop.filterbench import audit, catalogue, experiment, project, runner

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v41"


def synthetic():
    base = b'(property "Value" "4.7u")'
    files = {
        "board": base + b"\n(segment (start 12 15) (end 18 25))",
        "sch": base,
        "project": b'{"board":{"design_settings":{"rules":{"min_clearance":0.3}}}}',
        "LICENSE": b"rights",
    }
    return project.Project(dict(pcb="board", schematic="sch", project="project"), files, {})


def test_original_scope_and_read_only_export(tmp_path):
    before = synthetic()
    table = catalogue.items(ROOT)
    backup = deepcopy(before.snapshot)
    for mpn, item in table.items():
        p = tmp_path / mpn
        summary = project.export(before, item, p)
        files = review.files(p)
        receipt = project.inspect(before, files, table)
        assert receipt["part"] == mpn and receipt["submitted"] == summary["submitted"]
        assert len(receipt["changed"]) == (0 if item["value"] == project.BASE else 2)
        with pytest.raises(ValueError, match="output_exists"):
            project.export(before, item, p)
    assert before.snapshot == backup


def test_explicit_negative_control_labels():
    labels = experiment.controls(synthetic(), catalogue.items(ROOT))
    assert len(labels) == 7 and {k: v["reason"] for k, v in labels.items()} == experiment.CONTROL


def test_invalid_metadata_and_bom():
    parts = catalogue.items(ROOT)
    p = next(iter(parts.values()))
    with pytest.raises(ValueError):
        project.order(p | dict(mpn="=formula"))
    with pytest.raises(ValueError):
        project.read_order(project.order(p) + b"fake\n", parts)
    with pytest.raises(ValueError):
        project.substitute(b'(property "Value" "4.7u")' * 2, "2.2u")
    with pytest.raises(ValueError):
        project.read_change(b'(property "Value" "4.7u")', b'(property "Value" "NaN")')


def test_recorded_cases_and_development_baselines():
    report = audit.load(ROOT)
    assert report["qualifies_as_control"] and all(report["negative"].values())
    assert report["totals"] == dict(
        projects=1,
        ordered_parts=8,
        passing_parts=3,
        distinct_values=7,
        passing_values=2,
        measured_corners_per_pass=[224, 224],
        part_status={"pass": 3, "electrical_failure": 5},
        new_model_trials=0,
        procurement_approvals=0,
    )
    strategies = runner.strategies(catalogue.items(ROOT), report)
    assert {k: v["status"] for k, v in strategies.items()} == {
        "unchanged": "electrical_failure",
        "smallest": "electrical_failure",
        "analytical": "pass",
    }
    assert all(r.get("procurement_verified") is not True for r in report["cases"].values())


@pytest.mark.parametrize(
    "fault",
    (
        "policy",
        "wrong_board",
        "warning",
        "wrong_cap",
        "duplication",
        "swapped_spice",
        "missing_spice",
        "altered_footprint",
        "order",
    ),
)
def test_readback_failure(fault):
    data = parse((ROOT / "measurements.json").read_bytes())
    case = next(c for k, c in data["runs"].items() if c["receipt"]["value"] == "1.5u")
    if fault == "policy":
        data["policy"] = "0" * 64
    elif fault == "wrong_board":
        case["cad"]["normalized"] = "0" * 64
    elif fault == "warning":
        case["cad"]["profile"] = "2" * 64
    elif fault == "wrong_cap":
        case["cad"]["value"] = "1u"
    elif fault == "duplication":
        case["receipt"]["submitted"] = data["runs"]["upstream"]["receipt"]["submitted"]
    elif fault == "swapped_spice":
        data["simulation"]["1.5u"] = data["simulation"]["1.8u"]
    elif fault == "missing_spice":
        data["simulation"].pop("1.8u")
    elif fault == "altered_footprint":
        case["cad"]["structure"]["changed"] = 1
    else:
        case["receipt"]["bom"] = "0" * 64
    with pytest.raises(ValueError):
        audit.inspect(ROOT, data)


def test_engine_fault_and_control_miss_prevent_qualification():
    first = parse((ROOT / "measurements.json").read_bytes())
    second = deepcopy(first)
    second["simulation"]["1.8u"] = dict(issue="timeout")
    second["controls"]["board_only"]["reason"] = "missed"
    result = audit.compare(ROOT, first, second)
    assert not result["qualifies_as_control"] and not result["negative"]["board_only"]
    assert result["totals"]["part_status"]["unresolved"] == 2
    assert all(
        case["passed"] is None for case in result["cases"].values() if case["value"] == "1.8u"
    )


def test_wrong_design_rejected_before_engine_use(monkeypatch):
    template = synthetic()
    parts = catalogue.items(ROOT)
    bad = dict(template.snapshot)
    monkeypatch.setattr(experiment, "cad", lambda *args: pytest.fail("invoked engine"))
    result = runner.check_one(template, parts, bad, "uninvoked")
    assert result["status"] == "invalid_delivery" and result["passed"] is False
