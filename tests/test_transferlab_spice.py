"""Only the public selected-case interface crosses into the SPICE runner."""

import copy
import json
import shutil
import subprocess

import pytest

from copperloop.transferlab import electrical, spice


def _cases(kind):
    channels = (
        [{"series_k": 220, "shunt_k": 820}] * 2
        if kind == "cc"
        else [{"series_k": 220, "shunt_k": 470}]
    )
    return electrical.spice_cases(electrical.evaluate(kind, channels))


@pytest.mark.parametrize("kind", ["cc", "pull"])
def test_contact_and_load_wiring_is_independent_of_reported_voltages(kind):
    cases = _cases(kind)
    original = spice._specs(cases)
    poisoned = copy.deepcopy(cases)
    for i, case in enumerate(poisoned):
        case["id"] = f"different-{i}"
        case["metrics"] = dict.fromkeys(case["metrics"], 0.9123456789)
    changed = spice._specs(poisoned)
    for key, (_, spec) in original.items():
        assert changed[key][1] == spec
        for forbidden in [".ic ", " ic=", " uic", ".include", ".lib ", ".measure ", ".param "]:
            assert forbidden not in spec[0].lower()
    dc = original["dc"][1][0]
    assert dc.count("Vshort") == 2 * sum(x["mode"] == "short" for x in cases)
    assert dc.count("Rload") == 2 * sum(x["mode"] == "loaded" for x in cases)
    assert dc.count("Rdriver") == len(cases)
    for i, x in enumerate(cases):
        connected = x["state"] == ("high" if kind == "cc" else "low")
        assert (f"Rdriverb{i} " in dc) == connected
        assert (f"Rdrivera{i} " in dc) != connected
    loaded, (deck, _) = original["tran"]
    assert ".model contact SW" in deck
    for i, x in enumerate(loaded):
        rail, driver = ("0", "src") if kind == "cc" else ("src", "0")
        assert f"Rlinet{i} linet{i} {rail} " in deck
        assert f"Rdrivert{i} dt{i} {driver} " in deck
        assert f"St{i} linet{i} dt{i} gatet{i} 0 contact" in deck
        assert f"Cpadt{i} padt{i} 0 " in deck and f"Clinet{i} linet{i} 0 " in deck
        assert x["mode"] == "loaded"


@pytest.mark.parametrize(
    "change",
    [
        {"id": "x\n.end"},
        {"channel": True},
        {"mode": "extra"},
        {"kind": "unknown"},
        {"state": "release"},
        {"load_k": None},
        {"series_k": "12k\n.control"},
        {"driver_k": 0},
        {"line_pf": float("nan")},
        {"legacy_ns": 0.1},
        {"deadline_ns": 1e9},
        {"metrics": {}},
        {"extra": 1},
        {"pad_pf": True},
    ],
)
def test_invalid_input_cannot_reach_engine(change, monkeypatch, tmp_path):
    monkeypatch.setattr(spice.shutil, "which", lambda _: pytest.fail("engine reached"))
    loaded = next(x for x in _cases("cc") if x["mode"] == "loaded")
    with pytest.raises(ValueError):
        spice.run([loaded | change], tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_case_bounds_and_open_vs_ground_are_not_interchangeable(tmp_path):
    cases = _cases("pull")
    opened = next(x for x in cases if x["mode"] == "open")
    shorted = next(x for x in cases if x["mode"] == "short")
    for bad in (
        [],
        [opened, opened],
        [opened] * 25,
        [opened | {"load_k": 0}],
        [shorted | {"load_k": None}],
    ):
        with pytest.raises(ValueError):
            spice.run(bad, tmp_path)
        assert not spice.audit(bad, {})


@pytest.mark.parametrize("issue", ["missing", "timeout", "version", "empty_file", "wrong_header"])
def test_faults_do_not_become_disagreement_or_confirmation(issue, monkeypatch, tmp_path):
    cases = _cases("cc")
    monkeypatch.setattr(spice.shutil, "which", lambda _: None if issue == "missing" else "ngspice")

    def fake(exe, folder, *args):
        if issue == "timeout":
            raise subprocess.TimeoutExpired(args, 30)
        if "--version" in args:
            return "ngspice-44.1" if issue == "version" else "ngspice-44.2"
        (folder / "observed.txt").write_text("time other\n" if issue == "wrong_header" else "")
        return ""

    monkeypatch.setattr(spice, "_invoke", fake)
    result = spice.run(cases, tmp_path)
    assert result["status"] == "unresolved" and result["errors"]
    assert result["disagreements"] == [] and result["observations"] == {}
    assert all(row["unresolved"] and not row["values"] for row in result["measurements"])
    assert spice.audit(cases, result)
    for bad in [
        None,
        {},
        result | {"status": "confirmed"},
        result | {"errors": {}},
        result | {"case_count": 0},
    ]:
        assert not spice.audit(cases, bad)
    assert not list(tmp_path.iterdir())


native = pytest.mark.skipif(not shutil.which("ngspice"), reason="native ngspice 44.2 required")


@native
@pytest.mark.parametrize("kind", ["cc", "pull"])
def test_real_switch_transients_and_independent_dc_with_offline_reduction(
    kind, tmp_path, monkeypatch
):
    cases = _cases(kind)
    original = copy.deepcopy(cases)
    result = spice.run(cases, tmp_path)
    assert result["status"] == "confirmed" and not result["errors"]
    assert result["ngspice"] == "44.2" and result["case_count"] == len(cases)
    assert not list(tmp_path.iterdir()) and original == cases
    assert len(cases) == len(result["measurements"]) == len(result["observations"]["dc"])
    for case, row, dc in zip(
        cases, result["measurements"], result["observations"]["dc"], strict=True
    ):
        assert case["id"] == row["id"] == dc["id"]
        assert set(row["values"]) == set(case["metrics"])
        assert all(row["abs_error"][k] <= spice.TOLERANCE[k] for k in case["metrics"])
        if case["mode"] == "short":
            assert dc["initial"][1] == dc["final"][1] == 0
        if case["state"] == "low" and kind == "cc":
            assert dc["final"] == [0, 0]
    records = result["observations"]["tran"]
    loaded = [case for case in cases if case["mode"] == "loaded"]
    assert len(records) == len(loaded) > 0
    assert {case["state"] for case in loaded} == {"high", "low"}
    for case, record in zip(loaded, records, strict=True):
        start, before, after, legacy, deadline = record["samples"]
        assert before[0] < 1e-9 < after[0]
        assert start[3] == before[3] and abs(after[3] - before[3]) == pytest.approx(1)
        assert legacy[0] == pytest.approx(1e-9 + case["legacy_ns"] * 1e-9, abs=1e-17)
        assert deadline[0] == pytest.approx(1e-9 + case["deadline_ns"] * 1e-9, abs=1e-17)
    monkeypatch.setattr(spice, "_invoke", lambda *_: pytest.fail("offline audit invoked ngspice"))
    assert spice.audit(cases, json.loads(json.dumps(result, allow_nan=False)))
    # Reuse the exact same native observations to test an incorrect reference.
    changed = copy.deepcopy(cases)
    wrong = next(case for case in changed if case["mode"] == "loaded")
    wrong["metrics"]["legacy_v"] += 0.01
    assert not spice.audit(changed, result)
    mismatch = spice._receipt(spice._specs(changed), "44.2", result["observations"], {})
    assert mismatch["deck_sha256"] == result["deck_sha256"]
    assert mismatch["status"] == "disagreement" and mismatch["disagreements"] == [wrong["id"]]
    assert spice.audit(changed, mismatch)
    for key in ["initial", "timing", "switch", "metrics", "order", "digest"]:
        tampered = copy.deepcopy(result)
        if key == "initial":
            tampered["observations"]["dc"][0]["initial"][0] += 0.1
        if key == "timing":
            tampered["observations"]["tran"][0]["samples"][3][0] += 0.1e-9
        if key == "switch":
            tampered["observations"]["tran"][0]["samples"][0][3] = 0.5
        if key == "metrics":
            tampered["measurements"][0]["values"]["pad_v"] += 0.2
        if key == "order":
            tampered["observations"]["dc"].reverse()
        if key == "digest":
            tampered["deck_sha256"]["dc"] = "0" * 64
        assert not spice.audit(cases, tampered)


@native
def test_second_phase_interruption_preserves_valid_static_evidence(monkeypatch, tmp_path):
    cases = _cases("pull")
    capture = spice._capture

    def fail(exe, folder, mode, *args):
        if mode == "tran":
            raise subprocess.TimeoutExpired([], 30)
        return capture(exe, folder, mode, *args)

    monkeypatch.setattr(spice, "_capture", fail)
    result = spice.run(cases, tmp_path)
    assert spice.audit(cases, result)
    assert result["status"] == "unresolved" and result["errors"] == {"tran": "ngspice_timeout"}
    assert result["observations"].keys() == {"dc"}
    assert all(set(row["values"]) == {"pad_v", "line_v"} for row in result["measurements"])
    assert any(row["unresolved"] for row in result["measurements"])
