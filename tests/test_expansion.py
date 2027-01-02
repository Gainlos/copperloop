import gzip
import json
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree

import pytest

from copperloop.cli import main
from copperloop.design import contract
from copperloop.expansion import audit, bench, controls, model, physical, spec, study
from copperloop.functional.fixture import InvalidArtifact
from copperloop.stress.brief import STRESS

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v23/controls"


def test_new_scenarios_keep_sensor_contract_and_corner_count():
    old = {s.key: s for s in STRESS.scenarios}
    assert len(list(spec.corners())) == 65
    for s in spec.EVENTS:
        if s.key in old:
            ref = old[s.key]
            assert (s.start, s.level, s.width_us, s.sensor_ohm, s.sensor_a) == (
                ref.dc,
                ref.level,
                ref.width_us,
                ref.load_ohm,
                ref.sink_a,
            )
            assert set(ref.checks).issubset(s.checks)
    assert sum(len(s.checks) for s in spec.EVENTS) == 61


def test_empty_controls_and_public_artifacts(tmp_path):
    out = tmp_path / "task"
    assert main(["expansion", "export", "P01", "--out", str(out)]) == 0
    assert (out / "project/submission.kicad_pcb").exists()
    assert (out / "project/submission.kicad_sch").exists()
    assert physical.read_patch(out / "patch.json")[0] == {}
    assert ElementTree.parse(out / "interface.svg").getroot().tag.endswith("svg")
    assert set(json.loads((out / "requirements.json").read_bytes())["existing"]["bom"]) == {
        "R1",
        "C1",
        "R2",
        "C2",
    }
    assert "solution" not in {x.name for x in out.rglob("*")}
    assert main(["harbor", "expansion", "P01", "--out", str(tmp_path / "package")]) == 0
    assert (tmp_path / "package/environment/public/interface.svg").read_bytes() == (
        out / "interface.svg"
    ).read_bytes()


def test_addition_catalogue_does_not_expand_prior_design_contract():
    patch = controls.route("A", "1.1k", "1.5u")
    assert physical.parse(json.dumps(patch).encode()) == patch
    with pytest.raises(InvalidArtifact, match="catalogue"):
        contract.validate(patch)
    for edit in [
        {"netlist": {**patch["netlist"], "R3": ["GND", "B"]}},
        {"bom": {"R3": "220R", "C3": "1.5u"}},
        {"place": {**patch["place"], "C3": [34, 18, True]}},
        {"tracks": [{"net": "VIN", "layer": "B.Cu", "points": [[1, 1], [2, 1]]}]},
        {"tracks": [{"net": "A", "layer": "B.Cu", "points": [[1, 1], [2, 4]]}]},
        {"remove": "C2"},
    ]:
        with pytest.raises(InvalidArtifact):
            physical.parse(json.dumps(patch | edit).encode())
    for raw in (b"{}" * 17000, b'{"tracks":[],"tracks":[]}', b"[]"):
        with pytest.raises(InvalidArtifact):
            physical.parse(raw)


def test_search_and_reused_stock():
    rows = model.enumerate_pairs()
    assert len(rows) == len(study.population()) == 672
    viable = [r for r in rows if r["available"] and r["nominal"] >= 0]
    robust = [r for r in viable if r["worst"] >= 0]
    assert len(viable) == 31 and len(robust) == 27 and {r["tap"] for r in robust} == {"VIN"}
    assert spec.purchase(spec.base()["bom"] | dict(R3="1k", C3="4.7u"))["shortage"] == {"4.7u": 50}


def test_independent_short_circuit_solution():
    bom = spec.base()["bom"] | dict(R3="1k", C3="1.5u")
    sim = model.predict("VIN", bom)
    # Two DC paths to ground in parallel, with four ohms of common lead impedance.
    a, b = 100000 + 440, 1000 + 1
    expected = 5 / (4 + a * b / (a + b))
    e = next(e for e in spec.EVENTS if e.key == "accessory_fault")
    assert sim[e.key, "nominal", e.checks[1]] == pytest.approx(expected, abs=1e-12)
    assert sim[e.key, "nominal", e.checks[0]] == pytest.approx(
        (5 - 4 * expected) * 100000 / a, abs=1e-12
    )


def test_archive_integrity_and_disagreements():
    result = audit.check(ARCHIVE)
    assert result["accepted"] and result["passes"] == 2 and result["measured"] == 8
    assert result["probes"] == 31720 and result["disagreements"] == 0
    with gzip.open(ARCHIVE / audit.EVIDENCE, "rb") as f:
        data = json.load(f)
    measured = next(i for i in data["readings"] if i["id"] == "joint")
    measured["values"][0] += 0.01
    assert not audit.summarize(data)["accepted"]
    measured["board"]["devices"]["R3"][1] = "OUT"
    with pytest.raises(ValueError, match="readback"):
        audit.summarize(data)


def test_cross_platform_residual_only_has_a_rounding_allowance():
    saved = dict(electrical=dict(max_error=dict(vaux=1e-7), gates=dict(near_short=True)))
    other = deepcopy(saved)
    other["electrical"]["max_error"]["vaux"] += 2e-14
    audit.verify_grade(saved, other)
    other["electrical"]["gates"]["near_short"] = False
    with pytest.raises(ValueError, match="native_grade"):
        audit.verify_grade(saved, other)
    observed = dict(electrical=dict(max_error=dict(vaux=bench.ERROR["vaux"])))
    crossing = deepcopy(observed)
    crossing["electrical"]["max_error"]["vaux"] += 1e-14
    with pytest.raises(ValueError, match="residual"):
        audit.verify_grade(observed, crossing)
