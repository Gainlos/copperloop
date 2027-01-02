"""The passive bench is exercised with constructed networks, never CAD source files."""

import copy
import json
import math
import shutil
import subprocess

import pytest

from copperloop.extension import electrical as e

S, M, G, T = "/LED_PWM", "/MON", "GND", "/T1"


def parts(*cells):
    rows = [("TP101", "MON", [M])] + [(ref, value, [a, b]) for ref, value, a, b in cells]
    return [
        dict(ref=name, value=value, nets=nets, x=100 + i, y=105, angle=90)
        for i, (name, value, nets) in enumerate(rows)
    ]


def rc(r="33k", c="150n"):
    return parts(("R105", r, S, M), ("C103", c, M, G))


@pytest.mark.parametrize(
    "update",
    [
        {"nets": ["/CTRL", M]},
        {"nets": [M, M]},
        {"nets": [S, "/T1\n.end"]},
        {"ref": "R101\n.control"},
        {"ref": "R100"},
        {"ref": "C103"},
        {"value": "1meg"},
        {"value": "1M\n.end"},
        {"value": True},
    ],
)
def test_invalid_circuit_rejected_before_execution(tmp_path, update):
    circuit = rc()
    circuit[1].update(update)
    with pytest.raises(ValueError):
        e.verify(circuit, tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_count_and_monitor_pin():
    base = rc()
    for circuit in (
        [],
        base[:1],
        base[1:],
        [base[0] | {"nets": [G]}, *base[1:]],
        base + base + base,
    ):
        with pytest.raises(ValueError):
            e._decks(circuit)


def test_no_solution_or_input_strings_injected_and_no_pin_order_dependency():
    example = rc("1M")
    decks = e._decks(example)
    swapped = [p | {"nets": p["nets"][::-1]} for p in reversed(example)]
    swapped[0]["ref"] = "C102"
    assert decks == e._decks(swapped)
    for mode, (text, _) in decks.items():
        for forbidden in [
            ".ic ",
            " ic=",
            ".include",
            ".lib ",
            ".measure ",
            ".param ",
            "R105",
            "C103",
            "1M",
        ]:
            assert forbidden not in text
        assert text.count("Radd") == 9
        assert text.count("Vshort") == (9 if mode == "fault" else 0)
        assert text.count("Cadd") == (9 if mode in {"step", "pwm"} else 0)
        assert " 990000\n" in text and " 1010000\n" in text and " 1000000\n" in text
    assert "PULSE(0 3.3 1u 1n 1n 24.999u 50u)" in decks["pwm"][0]
    assert "PWL(0 0 1u 0 1.001u 3.3)" in decks["step"][0]


def test_resistor_island_is_only_omitted_at_dc():
    circuit = parts(
        ("R104", "47k", S, M),
        ("C105", "330n", M, T),
        ("R102", "100k", "/T2", T),
        ("C104", "330n", "/T2", G),
    )
    decks = e._decks(circuit)
    assert decks["fault"][0].count("Radd") == decks["dc"][0].count("Radd") == 9
    assert decks["step"][0].count("Radd") == decks["pwm"][0].count("Radd") == 18


def test_last_exit_and_nonsettling_are_distinct_from_first_crossing():
    times = [0, 1e-6, 0.001, 0.023, 0.02301, 0.15]
    volts = [0, 0, 1, 1.06, 1.04, 1.01]
    evidence = e._step(times, volts, 1)
    assert e._settling(evidence, 1) == pytest.approx(23.004)
    assert e._settling(e._step(times, volts[:-1] + [0.94], 1), 1) is None
    with pytest.raises(e._Invalid):
        e._settling(evidence | {"tail": [0.94, 1.04]}, 1)


def test_similar_periods_with_wrong_operating_mean_do_not_pass():
    stable = [1.498, 1.502, 1.500]
    assert e._ripple([stable, stable], 3) == pytest.approx(4)
    assert e._ripple([stable, [1.498, 1.50201, 1.500]], 3) is None
    assert e._ripple([stable, stable], 2.999) is None


@pytest.mark.parametrize("issue", ["missing", "version", "timeout", "bad_header", "missing_file"])
def test_engine_faults_stay_unresolved_and_require_consistent_evidence(
    issue, tmp_path, monkeypatch
):
    monkeypatch.setattr(e.shutil, "which", lambda _: None if issue == "missing" else "ngspice")

    def invoke(exe, folder, *args):
        if issue == "timeout":
            raise subprocess.TimeoutExpired(args, 45)
        if "--version" in args:
            return "ngspice-44.0" if issue == "version" else "ngspice-44.2"
        if issue == "bad_header":
            (folder / "trace.txt").write_text("wrong\n")
        return ""

    monkeypatch.setattr(e, "_invoke", invoke)
    report = e.verify(rc(), tmp_path)
    assert report["status"] == "unresolved" and report["passed"] is None
    assert report["errors"] and report["failed"] == []
    assert e.audit(rc(), report) == report and not list(tmp_path.iterdir())
    for override in (
        {"status": "pass"},
        {"passed": False},
        {"errors": {}},
        {"observations": {"step": []}},
    ):
        with pytest.raises(ValueError):
            e.audit(rc(), report | override)


def test_failed_and_unresolved_gates_are_separate():
    raw = {"fault": [dict(corner=i, ctrl=0.66, mon=0, short_a=-0.12e-3) for i in range(9)]}
    errors = {"dc": "timeout", "step": "timeout", "pwm": "timeout"}
    first = e._receipt(e._decks(rc()), e.SPICE, raw, errors)
    assert first["gates"]["fault_current_ma"] and first["passed"] is None
    raw["fault"][3]["short_a"] = -math.nextafter(0.12e-3, math.inf)
    second = e._receipt(e._decks(rc()), e.SPICE, raw, errors)
    assert second["status"] == "electrical_failure"
    assert second["failed"] == ["fault_current_ma"] and "mon_gain" in second["unresolved"]
    assert e.audit(rc(), second) == second


native = pytest.mark.skipif(not shutil.which("ngspice"), reason="requires native ngspice 44.2")


@native
def test_measured_corners_vs_external_first_order_solution_and_receipt(tmp_path, monkeypatch):
    circuit = rc()
    result = e.verify(circuit, tmp_path)
    assert result["ngspice"] == "44.2" and result["errors"] == {}
    assert result["status"] == "pass" and result["passed"] is True
    assert result["corners"] == len(result["measurements"]) == 9
    assert not list(tmp_path.iterdir())
    for row in result["measurements"]:
        rs, load, rf, cf = (row[k] for k in ("source_ohm", "load_ohm", "r_factor", "c_factor"))
        measured = row["metrics"]
        bottom = 1 / (1 / 2490 + 1 / 1e6)
        old = 10000 + bottom
        resistance = 33000 * rf
        voltage = 3.3 / (1 + rs * (1 / old + 1 / (resistance + load)))
        assert measured["ctrl_gain"] == pytest.approx(voltage * bottom / old / 3.3)
        assert measured["mon_gain"] == pytest.approx(voltage * load / (resistance + load) / 3.3)
        fault = 3.3 / (1 + rs * (1 / old + 1 / resistance))
        assert measured["fault_ctrl_gain"] == pytest.approx(fault * bottom / old / 3.3)
        assert measured["fault_current_ma"] == pytest.approx(1000 * fault / resistance)
        if not rs:
            for name, top, lower, cap in (
                ("ctrl", 10000, bottom, 4.7e-6),
                ("mon", resistance, load, 150e-9 * cf),
            ):
                tau = cap / (1 / top + 1 / lower)
                high = 3.3 * lower / (top + lower)
                assert measured[name + "_t95_ms"] == pytest.approx(
                    1000 * math.log(20) * tau, abs=0.001
                )
                assert measured[name + "_ripple_mv_pp"] == pytest.approx(
                    1000 * high * math.tanh(12.5e-6 / tau), abs=0.005
                )
    monkeypatch.setattr(
        e.shutil, "which", lambda _: pytest.fail("offline audit ran native command")
    )
    assert e.audit(circuit, json.loads(json.dumps(result, allow_nan=False))) == result
    with pytest.raises(ValueError):
        e.audit(rc("47k"), result)
    for mutation in ("voltage", "corner", "status", "trace", "deck"):
        changed = copy.deepcopy(result)
        if mutation == "voltage":
            changed["observations"]["fault"][0]["short_a"] *= 2
        elif mutation == "corner":
            changed["observations"]["step"].reverse()
        elif mutation == "status":
            changed["passed"] = False
        elif mutation == "trace":
            changed["observations"]["pwm"][0]["mon"][0][0] += 1
        else:
            changed["deck_sha256"]["step"] = "0" * 64
        with pytest.raises(ValueError):
            e.audit(circuit, changed)


@native
@pytest.mark.parametrize(
    ("circuit", "failure"),
    [
        (parts(("C104", "330n", T, M), ("C101", "330n", G, T), ("R101", "33k", M, S)), None),
        (rc("22k", "220n"), "fault_current_ma"),
        (rc("68k", "100n"), "mon_t95_ms"),
        (rc("33k", "10n"), "mon_ripple_mv_pp"),
        (rc("1M", "1u"), "mon_gain"),
    ],
)
def test_native_series_capacitors_and_separate_negative_controls(tmp_path, circuit, failure):
    report = e.verify(circuit, tmp_path)
    assert report["errors"] == {}
    assert report["passed"] is (failure is None)
    if failure:
        assert failure in report["failed"]
    if failure == "mon_gain":
        assert "mon_ripple_mv_pp" in report["unresolved"]
        assert "mon_t95_ms" in report["failed"]
    assert e.audit(circuit, report) == report
