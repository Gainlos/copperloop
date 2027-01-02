"""Synthetic controls, offline mutation checks and optional Linux native witness."""

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from types import SimpleNamespace

import pytest

from copperloop.comparator import simulation as sim

NOMINAL = dict(
    part="TLV7041DBVR",
    v=3.3,
    rt=100000.0,
    rb=100000.0,
    rf=330000.0,
    ru=0.0,
    rl=100000.0,
    rd=100.0,
    off=0.0,
    ib=0.0,
    offset=0.0,
    hyst=0.007,
)
# Reference circuits at nominal loading. Each row holds the high and low
# output, REF in those same two states, and the inverting comparator states.
CONTROLS = (
    (
        NOMINAL | dict(part="TLV7031DBVR"),
        3.2962705004205213,
        0.00043366274179983187,
        1.866614539529016,
        1.4329517977291844,
        [1, 1, 0, 0, 1],
    ),
    (NOMINAL, 0.34375, 0.00043366274179983187, 1.478125, 1.4329517977291844, [1, 0, 0, 0, 1]),
    (
        NOMINAL | dict(ru=10000.0),
        2.9684579439252334,
        0.03306182991568648,
        1.823481308411215,
        1.4372449776204852,
        [1, 1, 0, 0, 1],
    ),
    (
        NOMINAL | dict(ru=100000.0),
        1.65,
        0.0037257785012865625,
        1.65,
        1.4333849708554325,
        [1, 1, 0, 0, 1],
    ),
    (
        NOMINAL | dict(ru=2200.0),
        3.2200686194182704,
        0.1437199447806769,
        1.8565879762392459,
        1.4518052558921943,
        [1, 1, 0, 0, 1],
    ),
    (
        dict(
            part="TLV7041DBVR",
            v=3.135,
            rt=99000.0,
            rb=101000.0,
            rf=333300.0,
            ru=10000.0,
            rl=95000.0,
            rd=50.0,
            off=2e-7,
            ib=-2e-9,
            offset=-0.008,
            hyst=0.002,
        ),
        2.805762421340848,
        0.015792202028742323,
        1.742729872348806,
        1.3788207133080965,
        [1, 1, 0, 0, 1],
    ),
)


def case(i=2):
    c, high, low, rh, rl, states = CONTROLS[i]
    return dict(
        corner=c.copy(),
        prediction=dict(
            high_v=high,
            low_v=low,
            ref_high_v=rh,
            ref_low_v=rl,
            sink_a=low / c["rd"],
            rise_v=rh + c["offset"] + c["hyst"] / 2,
            fall_v=rl + c["offset"] - c["hyst"] / 2,
            steps=states.copy(),
        ),
    )


def ideal(i=2):
    # Synthetic traces are for testing the audit path, never for native scoring.
    c, high, low, rh, rl, steps = CONTROLS[i]
    e, h2 = c["offset"], c["hyst"] / 2
    p = case(i)["prediction"]

    def trace(levels, states):
        rows = []
        for j, (vin, q) in enumerate(zip(levels, states, strict=True)):
            out, ref = (high, rh) if q else (low, rl)
            for k in (9, 10):
                rows.append(
                    [
                        (11 * j + k) * 1e-5,
                        c["v"],
                        vin,
                        q,
                        out,
                        ref,
                        ref + e + h2,
                        ref + e - h2,
                        0 if q else low / c["rd"],
                    ]
                )
        return rows

    return dict(
        steps=trace(sim._levels(c), [1, *steps]),
        bracket=trace(sim._challenge(p["rise_v"], p["fall_v"]), [1, 1, 0, 0, 1]),
    )


def receipt():
    return sim._receipt([case()], "44.2", [ideal()], {})


@pytest.mark.parametrize("i", range(len(CONTROLS)))
def test_controls(i):
    row = case(i)
    result = sim._receipt([row], "44.2", [ideal(i)], {})
    assert sim.audit([row], json.loads(json.dumps(result)))
    assert result["status"] == "confirmed"
    measured = result["measurements"][0]
    assert len(measured["step_v"]) == 5
    assert measured["values"]["steps"] == row["prediction"]["steps"]
    for edge in ("rise", "fall"):
        low, high = measured[edge + "_bracket_v"]
        assert low < measured["values"][edge + "_v"] < high and high - low < 1.1e-6


def test_unfitted_schmitt_switch_and_open_drain():
    release = case(1)["corner"]
    pulse = sim._levels(release)
    deck = sim._deck(release, pulse)
    assert "Sstate one state center sense" in deck
    assert "Vmeter meter 0 0" in deck and "Cload out 0 20p" in deck
    assert "Rup " not in deck and "Shigh " not in deck and "Goff " in deck
    assert "0.34375" not in deck
    assert ".ic " not in deck and " uic" not in deck.lower()
    assert "Shigh " in sim._deck(case(0)["corner"], pulse)
    assert "Rup dd out 10000" in sim._deck(case()["corner"], pulse)


@pytest.mark.parametrize(
    "patch",
    [
        {"part": "TLV7041SDBVR"},
        {"part": "TLV7041DBVR\n.end"},
        {"v": True},
        {"ru": "1k"},
        {"rd": 0},
        {"rl": -1},
        {"rt": 1},
        {"rb": float("inf")},
        {"rf": 330},
        {"hyst": float("nan")},
        {"offset": 0.9},
        {"ib": 0.1},
        {"part": "TLV7031DBVR", "off": 2e-7},
        {"unknown": 1},
    ],
)
def test_invalid_components(patch, tmp_path):
    c = case()
    c["corner"].update(patch)
    with pytest.raises(ValueError):
        sim.run([c], tmp_path)
    assert not sim.audit([c], receipt())


@pytest.mark.parametrize("bad", [[], [case()] * 65, None, [{}], [case() | dict(extra=1)]])
def test_malformed_list(bad, tmp_path):
    with pytest.raises(ValueError):
        sim.run(bad, tmp_path)


@pytest.mark.parametrize(
    "patch",
    [
        dict(steps=[1, 1, 0, 0, True]),
        dict(steps=[0]),
        dict(high_v=None),
        dict(ref_high_v=float("nan")),
        dict(extra=1),
        dict(sink_a="-1u"),
    ],
)
def test_bad_prediction(patch, tmp_path):
    row = case()
    row["prediction"].update(patch)
    with pytest.raises(ValueError):
        sim.run([row], tmp_path)


@pytest.mark.parametrize("key", [*sim._VOLTAGES, "sink_a", "steps"])
def test_disagreement_is_auditable_and_decks_unchanged(key):
    row = case()
    if key == "steps":
        row["prediction"][key][3] = 1
    else:
        row["prediction"][key] += 3e-9 if key == "sink_a" else 3e-6
    result = sim._receipt([row], "44.2", [ideal()], {})
    assert result["status"] == "disagreement" and result["disagreements"] == [0]
    assert result["measurements"][0]["disagreement"] == [key]
    assert result["deck_sha256"] == receipt()["deck_sha256"]
    assert sim.audit([row], result)
    assert not sim.audit([case()], result)


@pytest.mark.parametrize("which", ["steps", "bracket"])
@pytest.mark.parametrize("column", range(9))
def test_sample_tamper_even_with_new_digest(which, column):
    result = receipt()
    result["observations"][0][which][3][column] += 1e-3
    result["observations_sha256"] = sim._sha(sim._json(result["observations"]))
    assert not sim.audit([case()], result)


@pytest.mark.parametrize("which", ["steps", "bracket"])
def test_false_memory_with_locally_consistent_kcl(which):
    obs = ideal()
    # Fake the opposite state on a complete plateau, preserving all DC equations.
    for i in (4, 5):
        obs[which][i][3:] = obs[which][i + 2 if which == "steps" else i - 2][3:]
    with pytest.raises(ValueError, match="history|bracket"):
        sim._receipt([case()], "44.2", [obs], {})


@pytest.mark.parametrize(
    "key,value",
    [
        ("ngspice", "44.1"),
        ("case_count", True),
        ("measurements", []),
        ("observations", []),
        ("columns", []),
        ("disagreements", [0]),
        ("errors", {"stairs": "history"}),
        ("absolute_tolerance_a", 1),
        ("cases_sha256", ""),
        ("observations_sha256", ""),
        ("deck_sha256", []),
        ("extra", False),
        ("status", "disagreement"),
        ("max_abs_error_v", 2.0),
    ],
)
def test_claim_tamper(key, value):
    assert not sim.audit([case()], receipt() | {key: value})


def test_missing_and_wrong_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(sim.shutil, "which", lambda _: None)
    missing = sim.run([case()], tmp_path)
    assert missing["status"] == "unresolved" and missing["errors"] == {"engine": "ngspice_missing"}
    assert sim.audit([case()], missing)
    assert not sim.audit([case()], missing | dict(errors={"engine": "fake"}))
    monkeypatch.setattr(sim.shutil, "which", lambda _: "ngspice")
    monkeypatch.setattr(sim, "_invoke", lambda *_: "ngspice-44.1")
    wrong = sim.run([case()], tmp_path)
    assert wrong["status"] == "unresolved" and wrong["errors"] == {"engine": "ngspice_version"}
    assert sim.audit([case()], wrong)


def test_partial_run_and_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(sim.shutil, "which", lambda _: "ngspice")
    monkeypatch.setattr(sim, "_invoke", lambda *_: "ngspice-44.2")
    raw = ideal()
    planned = [raw["steps"], raw["bracket"], raw["steps"]]

    def timeout(*args):
        if planned:
            return planned.pop(0)
        raise subprocess.TimeoutExpired("ngspice", 15)

    monkeypatch.setattr(sim, "_capture", timeout)
    batch = [case(), case()]
    incomplete = sim.run(batch, tmp_path)
    assert incomplete["status"] == "unresolved" and incomplete["errors"] == {
        "bracket": "ngspice_timeout"
    }
    assert len(incomplete["observations"]) == 1 and sim.audit(batch, incomplete)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "message",
    [
        b"doAnalyses: TRAN: Timestep too small",
        b"Warning: singular matrix",
        b"Error: vector not found",
        b"fatal error",
        b"simulation interrupted",
        b"simulation(s) aborted",
    ],
)
def test_engine_failure_despite_zero_exit(message, tmp_path, monkeypatch):
    monkeypatch.setattr(
        sim.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=message, returncode=0)
    )
    with pytest.raises(ValueError, match="ngspice_diagnostic"):
        sim._invoke("ngspice", tmp_path, "-b", "bench.cir")


@pytest.mark.skipif(
    sys.platform != "linux" or not shutil.which("ngspice"), reason="isolated Linux ngspice only"
)
def test_native_trajectories_and_false_predictions(tmp_path):
    controls = [case(i) for i in range(len(CONTROLS))]
    bad = deepcopy(controls[1])
    bad["prediction"]["high_v"] = 3.3
    bad["prediction"]["steps"] = [1, 1, 0, 0, 1]
    inputs = [*controls, bad, case(1)]
    result = sim.run(inputs, tmp_path)
    assert result["errors"] == {} and result["status"] == "disagreement"
    assert result["disagreements"] == [len(controls)]
    assert sim.audit(inputs, result)
    pp, bare, normal, weak, strong = [m["values"] for m in result["measurements"][:5]]
    assert pp["high_v"] > 3.2 and pp["steps"] == [1, 1, 0, 0, 1]
    assert abs(bare["high_v"] - 0.34375) < 2e-6 and bare["steps"] == [1, 0, 0, 0, 1]
    assert normal["high_v"] > 2.31 and normal["sink_a"] < 0.0005
    assert weak["high_v"] < 2.31 and strong["sink_a"] > 0.0005
    assert result["observations"][1] == result["observations"][-1] == result["observations"][-2]
    assert not list(tmp_path.iterdir())
