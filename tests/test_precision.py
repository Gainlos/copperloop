from copy import deepcopy

import pytest

from copperloop.expansion import audit, precision, spec


def test_prediction_tolerance_cannot_change_a_gate_or_native_value():
    sample = dict(predicted=4.19999999999999, measured=4.2, signal="vaux", low=4.2, high=5)
    grade = dict(electrical=dict(max_error={"vaux": 1e-9}, disagreements=[sample]))
    saved = deepcopy(grade)
    saved["electrical"]["disagreements"][0]["predicted"] -= 1e-14
    audit.verify_grade(saved, grade)
    for change in [dict(predicted=4.2), dict(measured=4.19999999999999), dict(predicted=4.19)]:
        saved["electrical"]["disagreements"] = [sample | change]
        with pytest.raises(ValueError, match="prediction"):
            audit.verify_grade(saved, grade)


def test_waveform_time_brackets_cannot_skip_a_step():
    check = next(c for e in spec.EVENTS for c in e.checks if c.signal == "vaux" and c.us == 250)
    t = (check.us + 100) * 1e-6
    pairs = [[t - 1e-8, 4.19], [t + 1e-8, 4.21]]
    assert precision.interpolate(pairs, check, 0.025) == pytest.approx(4.2)
    for bad in (
        [[t + 1e-10, 4.19], pairs[1]],
        [[t - 2e-8, 4.0], pairs[1]],
        pairs[::-1],
        [[t - 1e-8, float("nan")], pairs[1]],
    ):
        with pytest.raises(ValueError, match="time bracket"):
            precision.interpolate(bad, check, 0.025)


def test_selected_circuit_contains_exactly_the_requested_corner():
    from copperloop.expansion import physical, study

    data = physical.design(study.population()["0400"])
    devices = {ref: [label, *data["netlist"][ref]] for ref, label in data["bom"].items()}
    event = next(e for e in spec.EVENTS if e.key == "combined")
    for i in (0, 1, 10, 11, 21, 64):
        raw = precision.netlist(event, i, event.checks[0], devices, 0.05)
        assert raw.count("Vsrc") == 1
        assert raw.count("R3_") == 1 and f"R3_{i} " in raw
        assert f"C1_{i} " in raw and f"Vsrc{i} " in raw and ".measure" not in raw


def test_invalid_submissions_never_launch_review_or_persist_submitted_bytes(tmp_path):
    from copperloop.expansion import reviewed

    path = tmp_path / "bad.json"
    path.write_bytes(b"not a valid patch")
    result = reviewed.evaluate(path, tmp_path / "rejected")
    assert result["passed"] is False and result["status"] == "invalid_artifact"
    assert result["artifacts"] == {}


def test_archived_waveform_is_bound_to_one_patch_without_any_native_process(monkeypatch):
    import gzip
    import json
    from pathlib import Path

    from copperloop.expansion import reviewed

    root = Path(__file__).resolve().parents[1] / "docs/evaluation/v23/census"
    with gzip.open(root / audit.EVIDENCE, "rb") as f:
        case = json.load(f)["readings"][399]
    assert case.pop("id") == "0400"
    points = [
        p
        for p in json.loads((root / "refined/measurements.json").read_bytes())
        if p["id"] == "0400"
    ]
    monkeypatch.setattr(
        precision, "simulate", lambda *_: pytest.fail("Offline audit invoked ngspice")
    )
    result = reviewed.refine(case, "0400", points)
    assert len(points) == 3 and not result["unstable"]
    assert result["status"] == "electrical_failure" and result["passed"] is False
    assert result["changes"] == [{"index": 2132, "original": 4.2, "reviewed": 4.199999969679493}]
    for bad in (points[:-1], [None] * 3, list(reversed(points)), points + [points[0]]):
        with pytest.raises(ValueError):
            reviewed.refine(case, "0400", bad)
    with pytest.raises(ValueError, match="different precision"):
        reviewed.refine(case, "another", points)
    broken = deepcopy(points)
    for pair in broken[0]["samples"][1]["bracket"]:
        pair[1] += 0.0001
    result = reviewed.refine(case, "0400", broken)
    assert result["unstable"] == [points[0]["index"]]
    assert result["status"] == "verification_conflict" and result["passed"] is None
