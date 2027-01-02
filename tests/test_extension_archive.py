from argparse import Namespace
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, parse
from copperloop.extension import audit, controls, package, runner, trial
from copperloop.filterbench.project import Project

AR = Path(__file__).resolve().parents[1] / "docs/evaluation/v42"


@pytest.fixture
def captures():
    return parse((AR / "measurements.json").read_bytes())


def test_stored_development_qualification_does_not_mix_solver_and_controls():
    summary, raw = audit.load(AR)
    assert summary["identical"] and summary["calibrated"]
    assert len(summary["controls"]) == 15 and all(summary["controls"].values())
    counts = summary["totals"]
    assert (counts["witnesses"], counts["rejected"], counts["model_trials"]) == (2, 12, 0)
    assert counts["baseline"] == "pass" and counts["used"] == 48
    assert len(audit.rows(AR)) == 16
    cases = summary["cases"]
    assert cases["slow"]["failed"] == ["mon_t95_ms"]
    assert cases["slow"]["unresolved"] == ["mon_ripple_mv_pp"]
    assert cases["engine_outage"]["status"] == "unresolved"
    actual = raw["cases"]["nominal"]["electrical"]["measurements"]
    assert all(actual[-1]["gates"].values())
    assert sum(not row["gates"]["mon_ripple_mv_pp"] for row in actual) == 4


@pytest.mark.parametrize(
    "path,value",
    [
        ("source", "f" * 64),
        ("solver.stats.used", 12),
        ("cases.lowpass.physical.checks.native", 1),
        ("cases.divider.physical.parts", []),
        ("cases.open_circuit.physical.after.types", {}),
        ("cases.bill.issue", "unchanged"),
        ("cases.engine_outage.electrical.errors", {}),
        ("cases.slow.electrical.unresolved", []),
        ("cases.short_circuit.electrical", "pass"),
        ("cases.nominal.electrical.passed", True),
        ("cases.nominal.status", "pass"),
        ("cases.search.receipt.plan", "0" * 64),
        ("cases.short_current.receipt.bom", "f" * 64),
        ("cases.divider.physical.before.structure.nets", 5),
        ("cases.ripple.physical.libraries", "1" * 64),
        ("cases.search.submitted", "f" * 64),
    ],
)
def test_reject_fabricated_development_receipts(captures, path, value):
    fields = path.split(".")
    obj = captures
    for k in fields[:-1]:
        obj = obj[k]
    obj[fields[-1]] = value
    with pytest.raises(ValueError):
        audit.inspect(AR, captures)


def test_changed_native_artifact_even_with_same_observations(captures):
    latest = deepcopy(captures)
    latest["cases"]["lowpass"]["physical"]["after"]["saved"] = "3" * 64
    result = audit.compare(AR, captures, latest)
    assert not result["identical"] and not result["calibrated"]
    assert result["cases"]["lowpass"] == dict(status="unresolved", issue="replay_disagreement")
    assert result["cases"]["divider"]["status"] == "pass"
    assert result["totals"]["witnesses"] == 1


def test_distinct_files_and_outage_not_failure(tmp_path, captures):
    fp = tmp_path / "measurements.json"
    fp.write_bytes(canonical(captures))
    with pytest.raises(ValueError, match="distinct_replays"):
        runner.run(Namespace(archive=AR, action="compare", runs=[tmp_path, tmp_path]))
    captures["cases"]["lowpass"] = dict(
        status="unresolved", issue="timeout", submitted=captures["submissions"]["lowpass"]
    )
    result = audit.compare(AR, captures, captures)
    assert result["identical"] and not result["calibrated"]
    assert result["totals"]["rejected"] == 12
    assert not result["controls"]["lowpass"]


def test_search_abstention_is_preserved(captures):
    captures["solver"]["design"] = None
    captures["solver"]["stats"]["status"] = "no_free_row"
    captures["submissions"]["search"] = None
    captures["cases"]["search"] = dict(status="no_submission", submitted=None)
    result = audit.compare(AR, captures, captures)
    assert result["totals"]["baseline"] == "no_submission"
    assert result["calibrated"]


def test_exclusive_scope_and_native_boundary(monkeypatch, tmp_path):
    def add(doc, parts, tracks):
        return doc[:-1] + b"(addition))"

    monkeypatch.setattr(package.layout, "add", add)
    monkeypatch.setattr(package.schematic, "add", add)
    paths = dict(project="a.kicad_pro", pcb="a.kicad_pcb", schematic="a.kicad_sch")
    fake = Project(paths, {p: b'(project (property "Value" "4.7u"))' for p in paths.values()}, {})
    results = controls.artifacts(fake)
    with pytest.raises(ValueError, match="duplicate_key"):
        package.decode(b'{"tracks":[],"tracks":[],"parts":[]}')
    for key, expect in audit.INVALID.items():
        grade = trial.evaluate("absent", fake, results[key])
        assert grade["status"] == "invalid_delivery" and grade["issue"] == expect
    raw = canonical(controls.divider())
    out = tmp_path / "project"
    files = package.compile_change(fake, raw)
    assert files == results["divider"]
    verified = package.verify(fake, files)
    assert verified["size"]["passives"] == 3
    assert package.publish(fake, raw, out)["submitted"] == verified["submitted"]
    with pytest.raises(ValueError, match="output_exists"):
        package.publish(fake, raw, out)


def test_report_offline_from_recorded_data_only(tmp_path):
    out = tmp_path / "single.html"
    args = Namespace(archive=AR, action="report", out=out)
    assert runner.run(args)["cases"] == 16
    assert "PWM" in out.read_text()
    with pytest.raises(ValueError, match="output_exists"):
        runner.run(args)
