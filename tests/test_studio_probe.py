"""Independent participant checks on synthetic networks and closed-form identities."""

import json
import math
import subprocess
import sys

import pytest

from copperloop.studio import probe

S, M, G, T = "/LED_PWM", "/MON", "GND", "/T1"


def design(*cells):
    rows = [("TP101", "MON", [M])] + [(ref, value, [a, b]) for ref, value, a, b in cells]
    return dict(
        parts=[
            dict(ref=ref, value=value, nets=nets, x=103 + i, y=110, angle=0)
            for i, (ref, value, nets) in enumerate(rows)
        ],
        tracks=[],
    )


def rc(r="33k", c="150n"):
    return design(("R104", r, S, M), ("C103", c, M, G))


def test_independent_import_graph():
    code = """import json,sys
from copperloop.studio import probe
assert probe.run(json.loads(sys.stdin.read()),probe.standard())["passed"]
print(json.dumps(sorted(k for k in sys.modules if k.startswith("copperloop."))))"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code],
        input=json.dumps(rc()),
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    assert json.loads(result.stdout) == [
        "copperloop.extension",
        "copperloop.extension.schema",
        "copperloop.studio",
        "copperloop.studio.probe",
    ]


def test_standard_is_fresh_and_all_nine_conditions_compare_to_hand_solution():
    plan = probe.standard()
    expected = probe.run(rc(), plan)
    assert expected["passed"] and expected["checks_passed"] and expected["status"] == "clean"
    assert not any(expected["coverage"].values())
    assert probe.run(rc(), plan | {"conditions": "all"}) == expected
    assert json.loads(json.dumps(expected, allow_nan=False)) == expected
    plan["limits"]["ctrl_gain"][0] = 0
    plan["conditions"][0][1] = 10
    assert probe.run(rc(), probe.standard()) == expected
    rows = expected["rows"]
    assert len(rows) == len({tuple(row["condition"]) for row in rows}) == 9
    for row in rows:
        rs, load_m, process = row["condition"]
        rf, cf = {"low": (0.99, 0.8), "high": (1.01, 1.2), "nominal": (1, 1)}[process]
        load = load_m * 1e6
        r = 33000 * rf
        bottom = 1 / (1 / 2490 + 1e-6)
        ctrl = 10000 + bottom
        values = row["values"]
        v = 1 / (1 + rs * (1 / ctrl + 1 / (r + load)))
        assert values["mon_gain"] == pytest.approx(v * load / (r + load), abs=6e-9)
        assert values["ctrl_gain"] == pytest.approx(v * bottom / ctrl, abs=6e-9)
        fault = 1 / (1 + rs * (1 / ctrl + 1 / r))
        assert values["short_ctrl_gain"] == pytest.approx(fault * bottom / ctrl, abs=6e-9)
        assert values["short_ma"] == pytest.approx(fault * 3300 / r, abs=6e-9)
        if not rs:
            for name, series, parallel, cap in (
                ("mon", r, load, 150e-9 * cf),
                ("ctrl", 10000, bottom, 4.7e-6),
            ):
                tau = cap / (1 / series + 1 / parallel)
                final = 3.3 * parallel / (series + parallel)
                assert values[name + "_t95_ms"] == pytest.approx(
                    math.log(20) * tau * 1000, abs=6e-9
                )
                assert values[name + "_ripple_mv_pp"] == pytest.approx(
                    1000 * final * math.tanh(12.5e-6 / tau), abs=6e-9
                )


@pytest.mark.parametrize(
    "network",
    [
        design(("R105", "33k", M, S), ("C102", "100n", M, G), ("C104", "100n", M, G)),
        design(("R105", "33k", M, S), ("C101", "330n", T, M), ("C105", "330n", G, T)),
        design(("R101", "10k", S, T), ("R102", "22k", T, M), ("C102", "150n", M, G)),
    ],
)
def test_equivalent_series_parallel_reduction(network):
    parts = network["parts"]
    result = probe.run(network, probe.standard())
    assert result["status"] in {"clean", "issues"} and not result["errors"]
    ref = parts[1]["value"]
    r = 32000 if ref == "10k" else 33000
    c = {"10k": 150, "33k": 200 if parts[2]["value"] == "100n" else 165}[ref] * 1e-9
    row = result["rows"][0]["values"]
    tau = 0.8 * c / (1 / (0.99 * r) + 1e-6)
    assert row["mon_t95_ms"] == pytest.approx(1000 * tau * math.log(20), abs=1e-7)
    assert row["short_ma"] == pytest.approx(3300 / (0.99 * r), abs=1e-7)
    reversed_parts = [item | {"nets": item["nets"][::-1]} for item in reversed(parts)]
    assert result == probe.run(network | {"parts": reversed_parts}, probe.standard())


def test_ladder_both_poles_and_interior_pwm_extrema():
    network = design(
        ("R101", "33k", S, T), ("C101", "100n", T, G), ("R104", "15k", T, M), ("C102", "220n", M, G)
    )
    row = probe.run(network, probe.standard())["rows"][0]
    assert row["failed"] == ["mon_t95_ms"]
    r1, r2, c1, c2 = 33000 * 0.99, 15000 * 0.99, 100e-9 * 0.8, 220e-9 * 0.8
    # Independently expand the transfer denominator of the two-stage ladder.
    d0 = 1 + (r1 + r2) / 1e6
    d1 = (r1 + r2) * c2 + r1 * c1 * (1 + r2 / 1e6)
    d2 = r1 * r2 * c1 * c2
    a, b = ((d1 + sign * math.sqrt(d1 * d1 - 4 * d0 * d2)) / (2 * d0) for sign in (1, -1))
    t = row["values"]["mon_t95_ms"] / 1000
    assert (a * math.exp(-t / a) - b * math.exp(-t / b)) / (a - b) == pytest.approx(0.05, abs=1e-10)

    def pwm(t):
        terms = [tau * math.exp(-t / tau) / (1 + math.exp(-25e-6 / tau)) for tau in (a, b)]
        return 3.3 / d0 * (0.5 - (terms[0] - terms[1]) / (a - b))

    sampled = max(abs(pwm(25e-6 * k / 2000)) for k in range(2001)) * 2000
    assert row["values"]["mon_ripple_mv_pp"] == pytest.approx(sampled, abs=1e-7)


def test_startup_is_last_entry_and_spike_between_endpoints():
    # Reaches 1 V at t=0 then rises through 1.05 V before finally settling.
    ms, _, span = probe._wave(1, [(1, 0.4), (2, -0.4)])
    assert span == pytest.approx([0, 1.1])
    assert ms == pytest.approx(-1000 * math.log((1 - math.sqrt(0.5)) / 2))


def test_no_storage_and_no_positive_reference_are_not_assumed_good():
    out = probe.run(design(("R101", "1M", S, M)), probe.standard())
    assert out["rows"][0]["values"]["mon_t95_ms"] == 0
    assert "mon_ripple_mv_pp" in out["rows"][0]["failed"]
    missing = probe.run(
        design(("C104", "1u", S, M)), dict(conditions="all", limits={"mon_t95_ms": 22})
    )
    assert missing["passed"] is None and missing["status"] == "unsupported"
    assert missing["rows"][0]["unresolved"] == ["mon_t95_ms"]
    assert missing["errors"] == ["no_positive_reference"]


def test_plan_selection_relaxation_stricter_thresholds_and_missed_fault():
    network = rc("22k", "220n")
    nominal = [100, 1, "nominal"]
    selected = probe.run(network, dict(conditions=[nominal], limits={"mon_gain": [0.9, 1]}))
    assert (
        selected["status"] == "incomplete"
        and selected["checks_passed"]
        and selected["passed"] is None
    )
    assert list(selected["rows"][0]["values"]) == ["mon_gain"]
    assert len(selected["coverage"]["missing_conditions"]) == 8
    assert "short_ma" in selected["coverage"]["missing_limits"]
    assert selected["coverage"]["relaxed_limits"] == []
    assert probe.run(network, probe.standard())["rows"][0]["failed"] == ["short_ma"]
    plan = probe.standard()
    plan["limits"]["short_ma"] = 0.18
    relaxed = probe.run(network, plan)
    assert (
        relaxed["status"] == "incomplete" and relaxed["checks_passed"] and relaxed["passed"] is None
    )
    assert relaxed["coverage"]["relaxed_limits"] == ["short_ma"]
    plan["limits"]["short_ma"] = 0.10
    strict = probe.run(network, plan)
    assert strict["status"] == "issues" and strict["passed"] is False
    plan["limits"]["short_ma"] = probe.run(rc(), probe.standard())["rows"][0]["values"]["short_ma"]
    close = probe.run(rc(), plan)
    assert close["status"] == "unsupported" and close["passed"] is None
    assert "threshold_resolution" in close["errors"]


@pytest.mark.parametrize(
    "changes",
    [
        {"conditions": []},
        {"conditions": [[100, 1, "nominal"]] * 2},
        {"conditions": [[0, 1, "low"]] * 10},
        {"conditions": [[0, 1, "nominal"]]},
        {"conditions": [[100, 1000000, "high"]]},
        {"conditions": [[False, 1, "low"]]},
        {"conditions": [[100, 1, "typical"]]},
        {"limits": {}},
        {"limits": {"dc": 1}},
        {"limits": {"short_ma": float("nan")}},
        {"limits": {"ctrl_t95_ms": float("inf")}},
        {"limits": {"short_ma": True}},
        {"limits": {"mon_gain": [1, 0.2]}},
        {"limits": {"ctrl_gain": [0, 2]}},
        {"limits": {"mon_step_v": [-10, 2]}},
        {"limits": {"mon_t95_ms": -1}},
        {"limits": {"mon_ripple_mv_pp": 1e9}},
        {"script": "anything"},
    ],
)
def test_malformed_plans_fail_closed(changes, monkeypatch):
    monkeypatch.setattr(probe, "_stamp", lambda *_: pytest.fail("unexpected computation"))
    result = probe.run(rc(), probe.standard() | changes)
    assert result["status"] == "invalid" and result["passed"] is None and result["errors"]
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize(
    "edit",
    [
        {"value": "not_a_component"},
        {"ref": "TP101"},
        {"nets": [S, S]},
        {"nets": [S, T]},
        {"nets": ["/CTRL", M]},
        {"angle": True},
        {"x": float("nan")},
    ],
)
def test_bad_components_do_not_create_positive_report(edit):
    net = rc()
    net["parts"][1].update(edit)
    assert probe.run(net, probe.standard())["status"] == "invalid"


def test_rejects_unusable_design_records():
    extra = design(("R101", "10k", S, M), ("C105", "47n", T, "/T2"), ("C104", "330n", "/T2", T))
    for invalid in (None, {"parts": rc()["parts"]}, rc() | {"tracks": [{}]}, extra):
        assert probe.run(invalid, probe.standard())["status"] == "invalid"


@pytest.mark.parametrize(
    "bad", [{}, {"short_ma": float("nan")}, {"short_ma": True}, {"short_ma": []}, None]
)
def test_missing_or_nonfinite_prediction_never_passes(monkeypatch, bad):
    monkeypatch.setattr(probe, "_predict", lambda *args: bad)
    result = probe.run(rc(), {"conditions": "all", "limits": {"short_ma": 0.12}})
    assert result["status"] == "unsupported" and result["passed"] is None
    json.dumps(result, allow_nan=False)


def test_singular_model_cannot_succeed(monkeypatch):
    def fail(*_):
        raise probe.np.linalg.LinAlgError

    monkeypatch.setattr(probe.np.linalg, "cholesky", fail)
    result = probe.run(rc(), probe.standard())
    assert result["status"] == "unsupported" and result["passed"] is None
    assert result["errors"] == ["network_unresolved"]
    assert len(result["rows"]) == 9


def test_validation_uses_fixed_error_and_no_analysis(monkeypatch):
    monkeypatch.setattr(probe, "_stamp", lambda *_: pytest.fail("unexpected computation"))
    proposal = rc()
    before = json.dumps(proposal)
    assert probe.validate(proposal) is None and json.dumps(proposal) == before
    for invalid in [None, {}, {"private": True}, rc() | {"tracks": [{"secret": "hidden"}]}]:
        with pytest.raises(ValueError, match="^invalid_design$"):
            probe.validate(invalid)

    def malformed(*_):
        raise TypeError("untrusted fields")

    monkeypatch.setattr(probe, "_circuit", malformed)
    with pytest.raises(ValueError, match="^invalid_design$"):
        probe.validate(proposal)


@pytest.mark.parametrize(
    "network",
    [
        design(
            ("R101", "47k", S, M),
            ("C101", "220n", M, T),
            ("R102", "33k", T, "/T2"),
            ("C102", "100n", "/T2", G),
        ),
        design(
            ("C101", "150n", S, M),
            ("R101", "22k", S, T),
            ("C102", "47n", T, G),
            ("R103", "33k", T, M),
            ("C104", "220n", G, M),
        ),
        design(
            ("R101", "10k", S, T),
            ("R102", "22k", T, M),
            ("R103", "470k", M, G),
            ("C104", "68n", T, M),
            ("C105", "150n", M, G),
        ),
    ],
)
def test_modal_solution_matches_direct_complex_nodal_solve(network):
    # Probe the ideal step response in the frequency domain independently
    # of the eigensolver, including DC-floating nodes and edge feed-through.
    cells = probe._circuit(network)
    for case in probe.standard()["conditions"]:
        g, c, b, d = probe._stamp(cells, case)
        dc, _ = probe._dc(g, b)
        modes = probe._modes(g, c, d, dc)
        for hz in (1, 170, 20000, 1000000):
            s = 2j * math.pi * hz
            observed = probe.np.linalg.solve(g + s * c, b + s * d)
            for port, terms in enumerate(modes):
                prediction = dc[port] + sum(a * s / (s + rate) for rate, a in terms)
                assert prediction == pytest.approx(observed[port], abs=1e-8)
