"""Development-grid controls and physical witness checks. No CAD or external tools."""

import json
from dataclasses import replace
from itertools import product
from math import exp

import numpy as np
import pytest

from copperloop.multiplex import limits, nodal, screen

DIRECT = ["shunt", 100, 220, 2200, 150]
ISOLATED = ["isolated", 56, 120, 33, 150]


@pytest.fixture(scope="module")
def results():
    return screen.report()


def test_full_grid_is_partitioned_and_all_gates_have_independent_negative_controls(results):
    expected = {
        "balanced": ((118, 3), (347, 18)),
        "headroom": ((107, 30), (0, 0)),
        "fault": ((19, 0), (193, 2)),
        "conflict": ((0, 0), (4, 0)),
    }
    covered = set()
    for case, counts in expected.items():
        profile = limits.fixture(case)
        for shape, count in zip(limits.SHAPES, counts, strict=True):
            row = results["profiles"][case]["shapes"][shape]
            assert row["population"] == 29**3 * 5
            assert (
                row["certified"] + row["proven_rejected"] + len(row["unresolved"])
                == row["population"]
            )
            assert not row["unresolved"]
            assert (row["nominal_pass"], row["certified"]) == count
            assert row["nominal_pass"] - row["nominal_uncertified"] == row["certified"]
            assert row["certified"] == len({tuple(d) for d in row["certificates"]})
            if row["nominal_fastest"]:
                d = row["nominal_fastest"]["design"]
                assert screen.inspect(case, d, nominal=True)["status"] == "nominal_pass"
                assert row["nominal_corner_violations"]
            for design in row["certificates"]:
                r = screen.assess(case, design)
                assert r["status"] == "certified"
                bounds, measured = r["bounds"], r["endpoint"]
                np.testing.assert_allclose(
                    list(bounds["steady"].values()), measured["bands"], atol=1e-12, rtol=0
                )
                np.testing.assert_allclose(bounds["tau_us"], measured["tau_us"], atol=1e-11, rtol=0)
                for name in limits.GATES[:4]:
                    assert bounds["metrics"][name] == pytest.approx(
                        measured["metrics"][name], abs=1e-10
                    )
                for name in limits.GATES[4:]:
                    assert bounds["metrics"][name] + 1e-12 >= measured["metrics"][name]
                cuts = [-1, *bounds["thresholds"], 2]
                for i, (lo, hi) in enumerate(measured["bands"]):
                    budget = profile.residual + profile.adc_error
                    assert cuts[i] < lo - budget <= hi + budget < cuts[i + 1]
            for gate, witness in row["only_gate_missed"].items():
                assert screen.inspect(case, witness)["failures"] == [gate]
                assert nodal.measure(case, witness)["failures"] == [gate]
                covered.add(gate)
    assert covered == set(limits.GATES)
    assert results["equal_weights"]["failures"] == ["gap"]
    assert json.dumps(results, allow_nan=False)


def test_transfer_and_added_capacitance_regression(results):
    for transfer in results["balanced_reuse"].values():
        assert transfer["balanced"] == []
        assert transfer["headroom"] == ["headroom"]
        assert transfer["fault"] == ["fault"]
    sweep = results["extra_capacitance"]
    assert [r["certified"] for r in sweep["sweep"]] == [30, 33, 31, 29, 28, 23, 20]
    [row] = [r for r in sweep["sweep"] if r["extra_pf"] == 5]
    assert [row[k] for k in ("retained", "lost_proven", "gained")] == [25, 5, 6]
    assert nodal.measure("headroom", sweep["fixed"], 5)["failures"] == ["settle"]
    assert screen.assess("headroom", row["current_best"], 5)["status"] == "certified"


@pytest.mark.parametrize("design", [DIRECT, ISOLATED])
def test_all_physical_records_obey_pin_kcl_and_extrema_map_back_to_their_inputs(design):
    measured = nodal.measure("balanced", design, 3)
    rows = list(nodal.corners("balanced", design, 3))
    assert measured["corner_count"] == len(rows) == 2048
    axes = {
        (
            *r["driver_k"],
            *r["legacy_k"],
            r["a_k"],
            r["b_k"],
            r["x_k"],
            r["adc_k"],
            r["c_pf"],
            r["adc_pf"],
            r["supply_v"],
        )
        for r in rows
    }
    assert len(axes) == 2048
    worst_legacy = worst_fault = 0
    for i, row in enumerate(rows):
        assert row["id"] == f"c{i:04d}" and row["extra_pf"] == 3
        a, b, x = row["a_k"], row["b_k"], row["x_k"]
        scale = row["supply_v"] * 1000
        for state in ("00", "01", "10", "11"):
            va, vb, p = row["dc"][state]
            mix = p if design[0] == "shunt" else p * (1 + x / row["adc_k"])
            incoming = (va - mix) / a + (vb - mix) / b
            outgoing = p / row["adc_k"] + (p / x if design[0] == "shunt" else 0)
            assert abs(incoming - outgoing) < 1e-12
            for j, voltage in enumerate((va, vb)):
                # Check source current balance independently of the two evaluator implementations.
                d, load = row["driver_k"][j], row["legacy_k"][j]
                v0 = row["baseline"][state][j]
                assert abs((int(state[j]) - v0) / d - v0 / load) < 1e-12
                assert (
                    abs(
                        (int(state[j]) - voltage) / d - voltage / load - (voltage - mix) / (a, b)[j]
                    )
                    < 1e-12
                )
            for rail in ("0", "1"):
                ca, cb, ua = row["clamp"][rail][state]
                rail_v = int(rail)
                m = rail_v if design[0] == "shunt" else rail_v - x * ua / scale
                drain = (m - ca) / a + (m - cb) / b + (m / x if design[0] == "shunt" else 0)
                assert abs(ua / scale - drain) < 1e-12
                worst_fault = max(worst_fault, abs(ua))
                for j, clamp_voltage in enumerate((ca, cb)):
                    worst_legacy = max(worst_legacy, abs(clamp_voltage - row["baseline"][state][j]))
        conductance = row["clamp"]["1"]["00"][2] / scale + 1 / row["adc_k"]
        tau = (row["c_pf"] + row["adc_pf"] + 3) / conductance / 1000
        assert abs(row["tau_us"] - tau) < 1e-10
        jump = max(abs(u[2] - v[2]) for u, v in product(row["dc"].values(), repeat=2))
        assert abs(row["glitch"] - jump * (1 - exp(-1.8 / tau))) < 1e-12
        assert abs(row["settle"] - jump * exp(-95 / tau)) < 1e-12

    assert measured["metrics"]["fault"] == pytest.approx(worst_fault, abs=1e-11)
    assert measured["metrics"]["legacy"] == pytest.approx(worst_legacy, abs=1e-13)
    selected = nodal.spice_cases("balanced", design, 3)
    assert len({r["id"] for r in selected}) == len(selected)
    targets = {}
    for row in selected:
        base = rows[int(row["id"][1:])]
        assert row == dict(base, targets=row["targets"])
        for key in row["targets"]:
            targets[key] = base
    assert targets.keys() == measured["witnesses"].keys()
    for key, detail in measured["witnesses"].items():
        r = targets[key]
        assert r["id"] == detail["corner"]
        if key in ("glitch", "settle"):
            assert r[key] == max(q[key] for q in rows)
        elif key in ("fast", "slow"):
            assert r["tau_us"] == measured["tau_us"][int(key == "slow")]
        elif key == "fault":
            assert abs(r["clamp"][detail["rail"]][detail["state"]][2]) == worst_fault
        elif key == "legacy":
            j = "AB".index(detail["pin"])
            v = r["clamp"][detail["rail"]][detail["state"]][j]
            assert abs(v - r["baseline"][detail["state"]][j]) == worst_legacy
        else:
            state = detail["state"]
            assert (
                r["dc"][state][2] == measured["bands"][int(state, 2)][int(key.startswith("high"))]
            )
    assert json.dumps(selected, allow_nan=False)


@pytest.mark.parametrize("case", ("balanced", "fault"))
def test_correlated_load_not_mixed_between_pulse_extrema(case):
    design = ["isolated", 47, 100, 56, 100]
    r = screen.assess(case, design)
    looser = r["bounds"]["steady"]["11"][1] * (1 - exp(-1.8 / r["bounds"]["tau_us"][0]))
    assert looser > 0.18
    assert r["status"] == "certified"
    assert r["endpoint"]["metrics"]["glitch"] <= r["bounds"]["metrics"]["glitch"] < 0.18


def test_direct_settling_monotonicity_and_unresolved_real_boundary():
    near = screen.assess("headroom", ["shunt", 120, 270, 560, 150], 8)
    assert near["status"] == "certified"
    assert near["bounds"]["metrics"]["settle"] == pytest.approx(
        near["endpoint"]["metrics"]["settle"], abs=1e-14
    )
    assert screen.assess("balanced", ISOLATED, 18.3)["status"] == "certified"
    uncertain = screen.assess("balanced", ISOLATED, 18.4)
    assert uncertain["status"] == "unresolved"
    assert uncertain["bounds"]["failures"] == ["settle"]
    assert uncertain["endpoint"]["status"] == "endpoint_pass"
    assert screen.assess("balanced", ISOLATED, 18.5)["status"] == "failed"


def test_implementations_independent_and_disagreement_never_passes(monkeypatch):
    def stop(*args, **kwargs):
        raise AssertionError("called other implementation")

    with monkeypatch.context() as m:
        m.setattr(screen, "_dc", stop)
        assert nodal.measure("balanced", ISOLATED)["status"] == "endpoint_pass"
    monkeypatch.setattr(nodal, "_Batch", stop)
    assert screen.inspect("balanced", ISOLATED)["status"] == "certified"
    monkeypatch.setattr(nodal, "measure", lambda *a: {"failures": ["span"]})
    with pytest.raises(ArithmeticError, match="conflicting_witness"):
        screen.assess("balanced", ISOLATED)


def test_incompatible_requirements():
    r = 3465 / limits.IMPOSSIBLE.fault_ua
    assert 1000 / (1000 + r) < limits.IMPOSSIBLE.min_high
    r = 3465 / limits.FAULT.fault_ua
    assert (1 - r / 2222) * 1000 / (1000 + r) < limits.FAULT.min_high
    old = 105 / (105 + 0.08)
    rout = 10000 * (old / limits.GUARDED.max_high - 1)
    tau = 10000 * rout / (10000 + rout) * 0.115
    assert limits.GUARDED.min_high * exp(-95 / tau) > limits.GUARDED.residual


@pytest.mark.parametrize(
    "case,design,extra,error",
    [
        ("balanced", ["shunt", 100, 220, 2200, 180], 0, "parts"),
        ("balanced", ["shunt", 100.0, 220, 2200, 150], 0, "parts"),
        ("balanced", ["isolated", True, 120, 33, 150], 0, "parts"),
        ("balanced", ["other", 100, 220, 2200, 150], 0, "shape"),
        ("balanced", {"shape": "isolated"}, 0, "design"),
        ("unknown", ISOLATED, 0, "profile"),
        (replace(limits.BALANCED, min_high=0), ISOLATED, 0, "profile"),
        ("balanced", DIRECT, -1, "extra_capacitance"),
        ("balanced", DIRECT, True, "extra_capacitance"),
        ("balanced", DIRECT, float("nan"), "extra_capacitance"),
        ("balanced", DIRECT, float("inf"), "extra_capacitance"),
        ("balanced", DIRECT, 10**500, "extra_capacitance"),
    ],
)
def test_invalid_or_tampered_fixture_inputs(case, design, extra, error):
    for check in (screen.inspect, screen.assess, nodal.measure, nodal.corners, nodal.spice_cases):
        with pytest.raises(ValueError, match=error):
            check(case, design, extra)
