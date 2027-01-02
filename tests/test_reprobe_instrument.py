"""Synthetic unit-port exercises. No participant data or retained projects."""

import json
import math
import shutil
import subprocess
from copy import deepcopy
from itertools import product

import numpy as np
import pytest

from copperloop.reprobe import instrument as sim


def _reference(c):
    """Synthetic oracle via scaling and squaring a 4D affine KCL generator."""
    s = c["schedule"]
    cc = c["kind"] == "cc"
    bias, drive = (0, 1) if cc else (1, 0)
    gb = 1 / c["line_k"]
    gd = 1 / c["driver_k"]
    gs = 1 / c["series_k"]
    gp = 1 / c["shunt_k"] + 1 / c["load_k"]
    active = drive == int(c["after"] == "high")
    old = 0 if active else gd
    new = gd - old
    line, pad = np.linalg.solve(
        [[gb + old + gs, -gs], [-gs, gs + gp]], [bias * gb + drive * old, 0.0]
    )

    def propagate(x, elapsed, coupled):
        # The last coordinate is a constant 1 for the ideal supply.
        link = 1 / s["ron_k"] if coupled else 0
        kcl = np.array(
            [
                [-gb - new - gs, gs, 0, bias * gb + drive * new],
                [gs, -gs - gp - link, link, 0],
                [0, link, -link, 0],
                [0, 0, 0, 0],
            ]
        )
        caps = np.array([c["line_pf"], c["pad_pf"], s["hold_pf"], 1])
        a = kcl * elapsed / caps[:, None]
        shifts = max(0, math.ceil(math.log2(4 * np.linalg.norm(a, np.inf))))
        a /= 2**shifts
        total = term = np.eye(4)
        for k in range(1, 18):
            term = (term @ a) / k
            total = total + term
        for _ in range(shifts):
            total = total @ total
        return total @ x

    state = np.array([line, pad, c["pre"], 1.0])
    samples = []
    for i in range(s["reads"]):
        state = propagate(state, s["gap_ns"] if i else s["wait_ns"], False)
        state = propagate(state, s["window_ns"], True)
        samples.append(state[:3].tolist())
    return samples


def _case(kind="cc", after="high", pre=0, **schedule):
    s = dict(wait_ns=8000, window_ns=24000, gap_ns=2000, reads=2, ron_k=1, hold_pf=8)
    s.update(schedule)
    c = dict(
        kind=kind,
        after=after,
        pre=pre,
        schedule=s,
        line_k=5.355,
        driver_k=22.0,
        series_k=222.2,
        shunt_k=1212.0,
        load_k=2000.0,
        line_pf=10.0,
        pad_pf=50.0,
    )
    if kind == "pull":
        c.update(
            line_k=9.5, driver_k=0.02, series_k=267.3, shunt_k=565.6, load_k=4700.0, pad_pf=40.0
        )
    c["samples"] = _reference(c)
    return c


@pytest.mark.parametrize("cases", [[], None, {}, [None], (_case(),), [_case()] * 33])
def test_reject_case_count_and_type(cases, tmp_path):
    with pytest.raises(ValueError):
        sim.run(cases, tmp_path)
    assert not sim.audit(cases, {})


@pytest.mark.parametrize(
    "field,value",
    [
        ("kind", "CC"),
        ("after", "LOW"),
        ("pre", True),
        ("pre", 0.0),
        ("pre", 2),
        ("line_k", 5.1),
        ("driver_k", 0.02),
        ("load_k", 4700),
        ("line_pf", 40),
        ("pad_pf", 40),
        ("series_k", 220),
        ("series_k", 222.201),
        ("shunt_k", 0),
        ("series_k", "222.2\n.end"),
        ("driver_k", float("inf")),
        ("pad_pf", False),
        ("line_k", float("nan")),
        ("load_k", 10**500),
        ("unexpected", 0),
        ("schedule", []),
        ("samples", [[0, 1, 2]]),
        ("samples", [[0, 1]] * 2),
        ("samples", [[0, 1, True]] * 2),
        ("samples", [[0, float("nan"), 0]] * 2),
        ("samples", [[0, 0, 0, 0]] * 2),
    ],
)
def test_reject_bad_trials(field, value, tmp_path):
    with pytest.raises(ValueError):
        sim.run([_case(), _case() | {field: value}], tmp_path)


@pytest.mark.parametrize("field", ["line_k", "driver_k", "load_k", "pad_pf"])
def test_not_interchangeable(field):
    with pytest.raises(ValueError):
        sim._decks([_case("pull") | {field: _case("cc")[field]}])


@pytest.mark.parametrize("field", ["wait_ns", "window_ns", "gap_ns", "reads", "hold_pf", "ron_k"])
def test_strict_schedule_bounds(field):
    case = _case()
    a, b = sim._BOUNDS[field]
    for value in (a - 1, b + 1, True, float(a), str(a), None):
        with pytest.raises(ValueError):
            sim._decks([case | {"schedule": case["schedule"] | {field: value}}])
    del case["schedule"][field]
    with pytest.raises(ValueError):
        sim._decks([case])


def test_decks_use_only_parts_and_stimuli():
    for cc in ("pull", "cc"):
        for after in ("high", "low"):
            c = _case(cc, after)
            assert sim._deck(c) == sim._deck(c | {"samples": [[0.123, 0.456, 0.789]] * 2})
            assert sim._deck(c) != sim._deck(c | {"pre": 1})
            assert sim._deck(c) != sim._deck(c | {"after": "high" if after == "low" else "low"})
            deck = sim._deck(c).lower()
            assert ".ic " not in deck and " uic" not in deck
            assert "sread h p track 0 acquire off" in deck
            assert "rseries l p" in deck and "rload p 0" in deck and "rshunt p 0" in deck
            assert ("sdrive l rail" in deck) == (cc == "cc")


def test_repeats_allowed_and_independent_resistors():
    cases = [_case()] * 32
    assert sim._decks(cases) == [sim._deck(cases[0])] * 32
    for x, y in product(sim._GRID, repeat=2):
        sim._validate(cases[0] | {"line_k": 5.1 * 1.05, "series_k": x * 1.01, "shunt_k": y * 0.99})


def test_absent_engine_and_pinned_version(monkeypatch, tmp_path):
    cases = [_case()]
    monkeypatch.setattr(shutil, "which", lambda _: None)
    result = sim.run(cases, tmp_path)
    assert result["errors"] == {"engine": "ngspice_missing"}
    assert result["status"] == "unresolved" and sim.audit(cases, result)
    assert not sim.audit(cases, result | {"status": "confirmed"})
    assert not sim.audit(cases, result | {"ngspice": sim.SPICE})
    assert not sim.audit(cases, result | {"case_count": True})
    assert not sim.audit(cases, result | {"observations": [[]]})
    assert not sim.audit(cases, result | {"errors": {"tran": "ngspice_missing"}})
    monkeypatch.setattr(shutil, "which", lambda _: "unused")
    monkeypatch.setattr(sim, "_invoke", lambda *args: "ngspice-44.21")
    result = sim.run(cases, tmp_path)
    assert result["ngspice"] == "44.21"
    assert result["errors"] == {"engine": "ngspice_version"}
    assert sim.audit(cases, result)


def test_timeout_preserves_unresolved_status(monkeypatch, tmp_path):
    def timeout(*_):
        raise subprocess.TimeoutExpired("test", timeout=1)

    monkeypatch.setattr(shutil, "which", lambda _: "unused")
    monkeypatch.setattr(sim, "_invoke", timeout)
    cases = [_case()]
    result = sim.run(cases, tmp_path)
    assert result["errors"] == {"engine": "ngspice_timeout"}
    assert sim.audit(cases, result)


@pytest.mark.parametrize(
    "diagnostic",
    [b"Error: bad model", b"Warning: issue", b"Timestep too small", b"tran simulation(s) aborted"],
)
def test_ignore_no_solver_diagnostic(monkeypatch, tmp_path, diagnostic):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, diagnostic)
    )
    with pytest.raises(ValueError, match="ngspice_diagnostic"):
        sim._invoke("unused", tmp_path)


@pytest.mark.skipif(not shutil.which("ngspice"), reason="needs pinned ngspice")
def test_real_solver_cases_and_audit(tmp_path):
    trials = [
        _case(k, state, pre) for k, state, pre in product(("cc", "pull"), ("high", "low"), (0, 1))
    ]
    trials.extend(
        [
            _case(
                "cc", "high", 1, wait_ns=1000, window_ns=1000, gap_ns=1000, ron_k=10, hold_pf=100
            ),
            _case(
                "pull", "low", 0, reads=1, wait_ns=1000, window_ns=1000, gap_ns=200000, hold_pf=1
            ),
            _case("pull", "high", 1, wait_ns=200000, window_ns=200000, gap_ns=200000, hold_pf=1),
            deepcopy(trials[0]),
        ]
    )
    # Change each voltage individually, including the discarded first read.
    for index in range(3):
        bad = deepcopy(trials[0])
        bad["samples"][0][index] += 1e-3
        trials.append(bad)
    result = sim.run(trials, tmp_path)
    assert not result["errors"], result["errors"]
    assert result["status"] == "disagreement"
    assert result["disagreements"] == [12, 13, 14]
    assert result["deck_sha256"][11:] == [result["deck_sha256"][0]] * 4
    assert sim.audit(trials, json.loads(json.dumps(result)))
    assert not sim.audit(trials[::-1], result)
    assert not sim.audit(trials, result | {"disagreements": []})
    assert not sim.audit(trials, result | {"status": "confirmed"})
    assert not sim.audit(trials, result | {"absolute_tolerance": 0.1})
    assert not sim.audit(trials, result | {"ngspice": "44.3"})
    assert not sim.audit(trials, result | {"observations": result["observations"][:-1]})
    tampered = deepcopy(result)
    tampered["measurements"][0]["samples"][0][0] += 1e-6
    assert not sim.audit(trials, tampered)
    for row, column in (
        (0, 0),
        (0, 1),
        (0, 2),
        (0, 3),
        (0, 6),
        (0, 7),
        (0, 8),
        (5, 8),
        (7, 5),
        (9, 8),
    ):
        tampered = deepcopy(result)
        tampered["observations"][0][row][column] += 0.001
        tampered["observations_sha256"] = sim._sha(sim._json(tampered["observations"]))
        assert not sim.audit(trials, tampered)
    valid = sim.run(trials[:2], tmp_path)
    assert valid["status"] == "confirmed"
    assert valid["max_abs_error"] <= 2e-6 and sim.audit(trials[:2], valid)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not shutil.which("ngspice"), reason="needs pinned ngspice")
def test_partial_trace_is_never_confirmed(tmp_path, monkeypatch):
    trials = [_case("pull", "low", 1), _case("cc", "high", 0)]
    read = sim._read
    calls = 0

    def truncated(path, case):
        nonlocal calls
        calls += 1
        if calls == 2:
            path.write_text(path.read_text().splitlines()[0] + "\n", encoding="ascii")
        return read(path, case)

    monkeypatch.setattr(sim, "_read", truncated)
    result = sim.run(trials, tmp_path)
    assert result["status"] == "unresolved" and result["errors"] == {"tran": "trace_window"}
    assert len(result["observations"]) == len(result["measurements"]) == 1
    assert sim.audit(trials, result)
    assert not sim.audit(trials, result | {"status": "confirmed", "errors": {}})
    assert not sim.audit(trials, result | {"ngspice": None})
    assert not sim.audit(trials, result | {"errors": {"engine": "unknown"}})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("text", ["ngspice-44.2-dev", "ngspice-44.2.1", "unknown"])
def test_requires_exact_engine_identity(text, tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: "unused")
    monkeypatch.setattr(sim, "_invoke", lambda *args: text)
    result = sim.run([_case()], tmp_path)
    assert result["errors"] == {"engine": "ngspice_version"}
    assert not result["observations"]
