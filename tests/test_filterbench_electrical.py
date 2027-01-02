"""Local fixture checks. Native integration uses only a locally available ngspice 44.2."""

import copy
import json
import math
import shutil
import subprocess

import pytest

from copperloop.filterbench import electrical as e

VALUES = [(1.0, "ripple"), (1.5, None), (1.8, None), (2.2, "t95"), (4.7, "t95")]


@pytest.mark.parametrize("value,failure", VALUES)
def test_model_uses_all_corners_and_correct_step_and_pwm_units(value, failure):
    report = e.evaluate(value)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["corners"] == len(report["measurements"]) == 32
    seen = set()
    for row in report["measurements"]:
        key = tuple(
            row[k] for k in ("r8_factor", "r11_factor", "source_ohm", "load_ohm", "c_factor")
        )
        seen.add(key)
        ra, rb, rs, rl, c = key
        ga = 1 / (10000 * ra + rs)
        gb = 1 / (2490 * rb) + (1 / rl if rl else 0)
        tau = value * c * 1e-6 / (ga + gb)
        gain = ga / (ga + gb)
        # Solve the fixed point of charge/discharge, independently of tanh.
        decay = math.exp(-25e-6 / tau)
        peak = (1 - decay) * gain * 3.3 / (1 - decay**2)
        assert row["gain"] == pytest.approx(gain)
        assert row["ripple_mv_pp"] == pytest.approx(1000 * peak * (1 - decay))
        assert 1 - math.exp(-row["t95_ms"] / (1000 * tau)) == pytest.approx(0.95)
        assert row["source_peak_ma"] == pytest.approx(3300 * ga)
    assert len(seen) == 32
    assert report["passed"] == (failure is None)
    assert [k for k, v in report["gates"].items() if not v] == ([failure] if failure else [])


@pytest.mark.parametrize("value", [None, True, -1, 0, "1.5", float("nan"), float("inf")])
def test_invalid_capacitance_cannot_reach_spice(value, tmp_path):
    with pytest.raises(ValueError):
        e.evaluate(value)
    with pytest.raises(ValueError):
        e.verify_spice(value, tmp_path / "work")
    assert not (tmp_path / "work").exists()


def test_deck_no_fitted_initial_conditions_or_precomputed_metrics():
    step, _ = e._deck(1.5, False)
    pwm, _ = e._deck(1.5, True)
    for deck in (step, pwm):
        for forbidden in (".ic ", " uic", " ic=", ".include", ".lib ", ".measure ", ".param "):
            assert forbidden not in deck.lower()
        assert sum(line.startswith("C5x") for line in deck.splitlines()) == 32
        assert sum(line.startswith("Rload") for line in deck.splitlines()) == 16
        assert sum(line.startswith("Rsrc") for line in deck.splitlines()) == 16
    assert "PWL(0 0 1u 0 1.001u 3.3)" in step
    assert "PULSE(0 3.3 1u 1n 1n 24.999u 50u)" in pwm


def test_missing_engine_stays_unresolved_and_cannot_be_promoted(monkeypatch, tmp_path):
    monkeypatch.setattr(e.shutil, "which", lambda _: None)
    result = e.verify_spice(4.7, tmp_path)
    assert result["status"] == "unresolved" and result["passed"] is None
    assert result["errors"] == ["ngspice_missing"]
    assert result["measurements"] == result["observations"] == []
    assert e.audit_spice(4.7, result) == result
    for bad in [
        result | {"passed": False},
        result | {"status": "pass"},
        result | {"observations": [{}]},
    ]:
        with pytest.raises(ValueError):
            e.audit_spice(4.7, bad)


@pytest.mark.parametrize("case", ["version", "timeout", "missing_trace", "bad_header"])
def test_engine_faults_do_not_count_as_circuit_failure(case, monkeypatch, tmp_path):
    monkeypatch.setattr(e.shutil, "which", lambda _: "ngspice")

    def fake(exe, folder, *args):
        if case == "timeout":
            raise subprocess.TimeoutExpired(args, 90)
        if "--version" in args:
            return "ngspice-44.1" if case == "version" else "ngspice-44.2"
        if case == "bad_header":
            (folder / "trace.txt").write_text("time v(fake)\n0 0\n")
        return ""

    monkeypatch.setattr(e, "_invoke", fake)
    result = e.verify_spice(1.5, tmp_path)
    assert result["status"] == "unresolved" and result["passed"] is None
    assert result["errors"] and e.audit_spice(1.5, result) == result
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not shutil.which("ngspice"), reason="requires native ngspice 44.2")
@pytest.mark.parametrize("cap,failure", VALUES)
def test_spice_44_2_measures_and_reaudits_all_corners(cap, failure, tmp_path):
    result = e.verify_spice(cap, tmp_path)
    assert result["ngspice"] == "44.2"
    assert result["errors"] == []
    assert len(result["observations"]) == len(result["measurements"]) == 32
    assert result["passed"] == (failure is None)
    assert result["gates"] == e.evaluate(cap)["gates"]
    assert all(
        result["max_abs_error"][k] <= limit for k, limit in result["absolute_tolerance"].items()
    )
    assert e.audit_spice(cap, json.loads(json.dumps(result, allow_nan=False))) == result
    edited = copy.deepcopy(result)
    edited["observations"][0]["minimum_source_a"] *= 2
    with pytest.raises(ValueError):
        e.audit_spice(cap, edited)
    drift = e._recompute(cap, edited["observations"])
    assert drift["passed"] is None and "disagreement_source_peak_ma" in drift["errors"]
    with pytest.raises(ValueError):
        e.audit_spice(cap, result | {"observations": result["observations"][::-1]})
    with pytest.raises(ValueError):
        e.audit_spice(cap, result | {"observations": result["observations"][:-1]})
    with pytest.raises(ValueError):
        e.audit_spice(cap, result | {"measurements": []})
    with pytest.raises(ValueError):
        e.audit_spice(cap * 2, result)
    edited = copy.deepcopy(result)
    edited["observations"][0]["previous_high_v"] += 0.001
    with pytest.raises(ValueError):
        e.audit_spice(cap, edited)


def test_portable_recomputation_is_independent_of_libm_and_ambient_precision(monkeypatch):
    from decimal import localcontext

    baseline = e.evaluate(1.5)
    with localcontext() as ctx:
        ctx.prec = 6
        monkeypatch.setattr(math, "tanh", lambda _: pytest.fail("platform-specific tanh"))
        assert e.evaluate(1.5) == baseline
