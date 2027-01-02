"""Check independent decks, retained SI evidence and incomplete simulation handling."""

import copy
import json
import shutil
import subprocess

import pytest

from copperloop.multiplex import nodal, spice

DIRECT = ["shunt", 100, 220, 2200, 150]
ISOLATED = ["isolated", 56, 120, 33, 150]


@pytest.mark.parametrize("design", [DIRECT, ISOLATED])
def test_only_physical_parameters_and_stimuli_can_enter_the_decks(design):
    cases = nodal.spice_cases("balanced", design, 5)
    poison = copy.deepcopy(cases)
    for c in poison:
        c.update(tau_us=456.123456789, glitch=0.123456789, settle=0.123456789)
        for table in (c["dc"], c["baseline"], *c["clamp"].values()):
            for state in table:
                table[state] = [0.123456789] * len(table[state])
    decks = spice._specs(cases)
    assert spice._specs(poison) == decks
    for deck, _ in decks.values():
        assert all(
            marker not in deck.lower()
            for marker in (
                "123456789",
                ".ic ",
                " ic=",
                " uic",
                ".include",
                ".lib ",
                ".measure ",
                ".param ",
                ".func ",
            )
        )
        parts = deck.split(".control")[0].splitlines()[1:]
        assert all(line[0] in "VRCI." for line in parts)
    dc, wave = decks["dc"][0], decks["tran"][0]
    assert dc.count("Vclip") == 8 * len(cases)
    assert dc.count("Itest") == len(cases)
    assert dc.count("Radc") == 5 * len(cases)  # four states and one impedance test
    assert wave.count("PWL(") == 6 * len(cases)
    assert wave.count("Cextra") == wave.count("Cadc") == 3 * len(cases)
    if design[0] == "shunt":
        assert "Rxt0x0 pt0x0 0 " in wave and " mh0x0 " not in dc
    else:
        assert "Rxt0x0 mt0x0 pt0x0 " in wave and " mh0x0 " in dc


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "c0000\n.end"},
        {"shape": "shunt\n.control"},
        {"id": "c2048"},
        {"supply_v": -1},
        {"driver_k": [1, 2]},
        {"legacy_k": [True, False]},
        {"a_k": 99.9},
        {"x_k": "10k"},
        {"extra_pf": -1},
        {"adc_pf": float("nan")},
        {"tau_us": float("inf")},
        {"pulse_us": 0},
        {"sample_us": 1e12},
        {"targets": []},
        {"targets": ["fault"]},
        {"clamp": {}},
        {"extra": 0},
    ],
)
def test_malformed_input_never_starts_the_engine(bad, monkeypatch, tmp_path):
    monkeypatch.setattr(spice.shutil, "which", lambda _: pytest.fail("engine lookup"))
    cases = nodal.spice_cases("balanced", DIRECT)
    cases[0].update(bad)
    with pytest.raises(ValueError):
        spice.run(cases, tmp_path / "workspace")
    assert not (tmp_path / "workspace").exists()
    assert not spice.audit(cases, {})


def test_incomplete_coverage_and_mixed_designs_are_rejected(tmp_path):
    cases = nodal.spice_cases("balanced", DIRECT)
    other = nodal.spice_cases("balanced", ISOLATED)
    for group in ([], cases[:1], cases[::-1], cases + [cases[-1]], [other[0], *cases[1:]]):
        with pytest.raises(ValueError):
            spice.run(group, tmp_path)


@pytest.mark.parametrize("problem", ["missing", "version", "timeout", "truncated", "diagnostic"])
def test_engine_failures_stay_unresolved(problem, monkeypatch, tmp_path):
    cases = nodal.spice_cases("balanced", DIRECT)
    monkeypatch.setattr(
        spice.shutil, "which", lambda _: None if problem == "missing" else "ngspice"
    )

    def simulate(args, **kwargs):
        assert (
            args[1] == "-n" and "HOME" in kwargs["env"] and kwargs["env"]["OMP_NUM_THREADS"] == "1"
        )
        if problem == "timeout":
            raise subprocess.TimeoutExpired(args, 45)
        message = b"ngspice-45.0" if problem == "version" else b"ngspice-44.2"
        if "-b" in args:
            if problem == "truncated":
                (kwargs["cwd"] / "read0.txt").write_text("")
            if problem == "diagnostic":
                message = b"Error: unexpected fixture"
        return subprocess.CompletedProcess(args, 0, stdout=message)

    monkeypatch.setattr(spice.subprocess, "run", simulate)
    receipt = spice.run(cases, tmp_path)
    assert receipt["status"] == "unresolved"
    assert not receipt["observations"] and not receipt["disagreements"]
    assert all(set(row["unresolved"]) == spice.TOLERANCE.keys() for row in receipt["measurements"])
    assert spice.audit(cases, receipt)
    assert not list(tmp_path.iterdir())
    for bad in (
        None,
        {},
        receipt | {"status": "confirmed"},
        receipt | {"errors": {}},
        receipt | {"case_count": 0},
    ):
        assert not spice.audit(cases, bad)


native = pytest.mark.skipif(not shutil.which("ngspice"), reason="native ngspice 44.2 required")


@native
@pytest.mark.parametrize(
    "case,design,extra,failed",
    [
        ("balanced", DIRECT, 0, False),
        ("balanced", ISOLATED, 0, False),
        ("headroom", ["shunt", 150, 330, 1800, 100], 5, True),
        ("fault", ["isolated", 47, 100, 56, 100], 0, False),
        ("balanced", ["shunt", 10, 10, 10, 100], 0, True),
        ("balanced", ["isolated", 2200, 2200, 2200, 470], 0, True),
    ],
)
def test_real_waveforms_and_dc_can_confirm_a_failing_design(
    case, design, extra, failed, tmp_path, monkeypatch
):
    cases = nodal.spice_cases(case, design, extra)
    source = copy.deepcopy(cases)
    assert (nodal.measure(case, design, extra)["status"] == "failed") == failed
    receipt = spice.run(cases, tmp_path)
    assert receipt["status"] == "confirmed" and not receipt["errors"]
    assert receipt["ngspice"] == "44.2"
    assert receipt["case_count"] == len(cases) and cases == source
    assert not list(tmp_path.iterdir())
    assert receipt["max_abs_error"].keys() == spice.TOLERANCE.keys()
    assert all(v <= spice.TOLERANCE[k] for k, v in receipt["max_abs_error"].items())
    for request, raw, tran, record in zip(
        cases,
        receipt["observations"]["dc"],
        receipt["observations"]["tran"],
        receipt["measurements"],
        strict=True,
    ):
        assert request["id"] == raw["id"] == tran["id"] == record["id"]
        assert not record["disagreement"] and not record["unresolved"]
        assert raw["states"]["11"][10] > 0 and raw["states"]["00"][14] < 0
        assert raw["states"]["00"][6] == 0
        t0, pre, post, peak, release, end = tran["samples"]
        assert t0[0] == 0 and pre[0] < 1e-9 < post[0]
        assert peak[0] == pytest.approx(1e-9 + 1.8e-6, abs=1e-16)
        assert end[0] == pytest.approx(1e-9 + 95e-6, abs=1e-16)
        assert t0[3] < peak[3] < end[3] and t0[6] > peak[6] > end[6]
        assert peak[7] > 0 and release[7] == 0 and end[9] < peak[9]
        for label in ("rise_glitch", "fall_glitch", "pulse_peak"):
            assert abs(record["values"][label] - request["glitch"]) < 2e-6
        for label in ("rise_settle", "fall_settle"):
            assert abs(record["values"][label] - request["settle"]) < 2e-6

    monkeypatch.setattr(spice, "_invoke", lambda *_: pytest.fail("replayed engine"))
    assert spice.audit(cases, json.loads(json.dumps(receipt, allow_nan=False)))
    changed = copy.deepcopy(cases)
    changed[0]["dc"]["01"][2] += 0.02
    changed[0]["clamp"]["1"]["00"][2] -= 1
    changed[0]["settle"] += 0.05
    assert not spice.audit(changed, receipt)
    mismatch = spice._receipt(changed, spice._specs(changed), "44.2", receipt["observations"], {})
    assert mismatch["status"] == "disagreement" and mismatch["disagreements"] == [cases[0]["id"]]
    assert set(mismatch["measurements"][0]["disagreement"]) == {"dc", "current_ua", "settle"}
    assert mismatch["deck_sha256"] == receipt["deck_sha256"]
    assert spice.audit(changed, mismatch)
    for field in ("deck", "baseline", "voltage", "drive", "clock", "order", "summary", "empty"):
        candidate = copy.deepcopy(receipt)
        obs = candidate["observations"]
        if field == "deck":
            candidate["deck_sha256"]["dc"] = "0" * 64
        elif field == "baseline":
            obs["dc"][0]["states"]["00"][2] += 0.1
        elif field == "voltage":
            obs["tran"][0]["samples"][3][3] += 0.2
        elif field == "drive":
            obs["tran"][0]["samples"][2][1] = 0
        elif field == "clock":
            obs["tran"][0]["samples"][5][0] += 1e-9
        elif field == "order":
            obs["dc"].reverse()
        elif field == "summary":
            candidate["measurements"][0]["values"]["pulse_peak"] += 0.01
        else:
            obs["dc"][0].pop("states")
        assert not spice.audit(cases, candidate)


@native
def test_tran_interruption_preserves_real_dc_only(monkeypatch, tmp_path):
    cases = nodal.spice_cases("balanced", ISOLATED)
    capture = spice._capture

    def interrupt(exe, folder, phase, *rest):
        if phase == "tran":
            raise subprocess.TimeoutExpired([], 45)
        return capture(exe, folder, phase, *rest)

    monkeypatch.setattr(spice, "_capture", interrupt)
    receipt = spice.run(cases, tmp_path)
    assert receipt["status"] == "unresolved"
    assert receipt["errors"] == {"tran": "ngspice_timeout"}
    assert receipt["observations"].keys() == {"dc"}
    assert all(row["unresolved"] == ["glitch", "settle"] for row in receipt["measurements"])
    assert not list(tmp_path.iterdir())
    assert spice.audit(cases, receipt)
