from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.concordance import audit, extra, recheck

ROOT = Path("docs/evaluation")
PAIRS = ROOT / "v54"
GROUND = ROOT / "v56"


def test_receipts_with_only_reported_item_order_changed():
    report = audit.load(PAIRS)
    result = report["totals"]
    assert result["cases"] == result["equivalent"] == result["confirmed"] == 8
    assert result["identical"] == 7 and result["changed_pairs"] == 1
    assert result["prior_records"] == result["matched"] == 32
    for name, row in report["rows"].items():
        if name.endswith("/full"):
            assert row["strict"] and row["first"]["pairs"] == 0
            assert row["first"]["orientations"] == 1
        else:
            assert row["first"]["status"] == row["repeat"]["status"] == "physical_failure"
    assert report["rows"]["PWR05-pull/masked"]["changed_pairs"] == 1


def test_all_historical_digests_bind_complete_grade_and_saved_board():
    key = "PWR10-cc/masked"
    row = parse((PAIRS / "measurements.json").read_bytes())["rows"][key]
    record = dict(row["grade"], submitted=row["submitted"])
    allowed = audit.alternatives(row["packet"])
    assert len(allowed) == 2
    prior = audit.histories(PAIRS)
    assert all(r["matched"] for r in audit.matches(key, record, allowed, prior))
    changed = deepcopy(record)
    changed["physical"]["checks"]["native"] = True
    answers = audit.matches(key, changed, allowed, prior)
    assert not any(r["matched"] for r in answers if r["kind"] == "grade")
    changed["physical"]["after"]["saved"] = "0" * 64
    assert not any(r["matched"] for r in audit.matches(key, changed, allowed, prior))


def test_mismatch_observed_in_prior_scan_is_kept():
    key = "PWR05-pull/masked"
    row = parse((PAIRS / "measurements.json").read_bytes())["rows"][key]
    record = dict(row["grade"], submitted=row["submitted"])
    options = audit.alternatives(row["packet"])
    assert len(options) == 128
    prior = audit.histories(PAIRS)
    prior[1][0]["scans"][key]["evidence"] = "0" * 64
    assert sum(not r["matched"] for r in audit.matches(key, record, options, prior)) == 1


def test_initial_builder_failure_is_preserved_and_retry_changes_only_number_parsing():
    assert recheck.pinned(GROUND) == recheck.POLICY
    s = b'(symbol (lib_id "Local:GND")(at 17.52 25.4 0)(property "Reference" "#PWR701")(property "Value" "GND"))'
    s = b"(kicad_sch " + s + b")"
    snapshot = {"a.sch": s, "b.pcb": b"protected"}
    values = extra.controls(snapshot, dict(schematic="a.sch"))
    assert values["floating"]["a.sch"] == s.replace(b"17.52", b"18.79")
    assert values["rail"]["a.sch"] == s.replace(b'"GND"', b'"VTEST"')
    assert snapshot["a.sch"] == s
    for item in values.values():
        assert item["b.pcb"] == snapshot["b.pcb"]
    with pytest.raises(ValueError, match="ground_marker"):
        extra.controls({"a.sch": s + s}, dict(schematic="a.sch"))


def test_extra_and_secondary_reasons_are_not_success():
    assert (
        recheck.classify(
            "CTL01-cc/uuid_bad",
            "reader",
            dict(decision="fail", reasons=["fixture_endpoints", "ground_value"]),
        )
        == "extra_reason"
    )
    assert (
        recheck.classify("CTL01-cc/rail", "native", dict(decision="fail", reasons=["scope"]))
        == "wrong_reason"
    )
    assert (
        recheck.classify("CTL01-cc/floating", "reader", dict(decision="pass", reasons=[]))
        == "false_accept"
    )
    assert (
        recheck.classify(
            "CTL01-cc/floating", "reader", dict(decision="unresolved", reasons=["unsupported"])
        )
        == "unresolved"
    )


def test_canonical_key_order_does_not_move_the_schematic_error_to_electrical():
    record = dict(
        checks={"endpoints": False, "nominal": False, "schematic": False},
        issues=["ground_dangling", "fixture_nominal", "fixture_endpoints"],
    )
    snapshot = recheck.stable_static(record)
    assert snapshot["reasons"] == {"endpoints": "fixture_endpoints", "nominal": "fixture_nominal"}
    assert "schematic" not in snapshot["checks"]


def test_repeated_native_and_rejected_grounded_readings():
    report = recheck.load(GROUND)
    totals = report["totals"]
    assert totals["cases"] == totals["stable"] == 32
    assert totals["matched_native"] == totals["matched_unrelated"] == 24
    assert totals["additional"] == 8 and totals["aborted_dispatch"]["launched"] == 0
    assert not totals["calibrated"]
    for name, item in report["rows"].items():
        if name.endswith(("/floating", "/rail")):
            assert item["confirmed"]
            assert "netlist" in item["readings"]["native"]["reasons"]
        elif name.endswith("uuid_bad"):
            assert item["readings"]["reader"]["label"] == "extra_reason"
