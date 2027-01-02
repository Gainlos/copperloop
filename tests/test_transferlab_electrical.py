"""Cross-check the transfer fixtures without reading projects or invoking SPICE."""

import json
import math
from dataclasses import replace
from itertools import product

import numpy as np
import pytest

from copperloop.transferlab import electrical as e


def _pair(a, b):
    return {"series_k": a, "shunt_k": b}


CC = [_pair(220, 820), _pair(220, 820)]
PULL = [_pair(220, 470)]


@pytest.mark.parametrize(
    ("kind", "inputs"),
    [
        ("CC", CC),
        ("cc", PULL),
        ("cc", CC + PULL),
        ("pull", CC),
        ("pull", []),
        ("pull", tuple(PULL)),
        ("pull", [_pair(True, 470)]),
        ("pull", [_pair(220, 470.0)]),
        ("pull", [_pair(220, 471)]),
        ("pull", [_pair(220, 0)]),
        ("pull", [{}]),
        ("pull", [PULL[0] | {"net": "supply"}]),
        ("pull", [None]),
        ([], PULL),
    ],
)
def test_rejects_wrong_shape_types_and_non_catalog_values(kind, inputs):
    with pytest.raises(ValueError):
        e.evaluate(kind, inputs)


@pytest.mark.parametrize(
    ("kind", "channels", "counts", "gates"),
    [
        ("cc", CC, [dict(loaded=384, open=48, short=48)] * 2, 21),
        ("pull", PULL, [dict(loaded=256, open=32, short=32)], 10),
    ],
)
def test_complete_coverage_and_auditable_extrema(kind, channels, counts, gates):
    r = e.evaluate(kind, channels)
    assert r["status"] == "passed" and r["passed"]
    assert r["failed"] == r["unresolved"] == []
    assert r["counts"] == counts
    assert len(r["gates"]) == gates
    assert e.audit(json.loads(json.dumps(r, allow_nan=False)))
    cases = e.spice_cases(r)
    assert cases == r["extrema"]
    assert [c["id"] for c in cases] == sorted({k for g in r["gates"].values() for k in g["cases"]})
    assert {c["mode"] for c in cases} == {"open", "short", "loaded"}
    assert {c["state"] for c in cases} == {"low", "high"}
    assert all(g["margin"] > e.EDGE for g in r["gates"].values())
    cases[0]["metrics"]["line_v"] = -1.0
    assert e.audit(r)


def _source(c, high):
    """Scalar Thévenin form, independent of the matrix stamping code."""
    r = c["line_k"]
    d = c["driver_k"]
    if c["kind"] == "cc":
        return (r / (r + d), r * d / (r + d)) if high else (0.0, r)
    return (1.0, r) if high else (d / (r + d), r * d / (r + d))


def _steady(c, high):
    src, r = _source(c, high)
    a, b, load = c["series_k"], c["shunt_k"], c["load_k"]
    bottom = b if load is None else load * b / (load + b)
    i = src / (r + a + bottom)
    return src - i * r, i * bottom


def _transient(c):
    # Characteristic roots of the scalar second-order equation. The second
    # capacitor's derivative must vanish at the instant of a line-side step.
    high = c["state"] == "high"
    _, r = _source(c, high)
    a, b, load = c["series_k"], c["shunt_k"], c["load_k"]
    x, y = _steady(c, high)
    x0, y0 = _steady(c, not high)
    u = (1 / a + 1 / r) / c["line_pf"]
    v = 1 / (a * c["line_pf"])
    w = 1 / (a * c["pad_pf"])
    z = (1 / a + 1 / b + 1 / load) / c["pad_pf"]
    fast = 0.5 * (u + z + math.sqrt((u - z) ** 2 + 4 * v * w))
    slow = (u * z - v * w) / fast

    def step(t, offset, slope):
        weight = (slope + fast * offset) / (fast - slow)
        return weight * math.exp(-slow * t) + (offset - weight) * math.exp(-fast * t)

    delay = 1.25 * math.log(10) * c["line_pf"] * r
    assert c["legacy_ns"] == pytest.approx(delay, abs=6e-10)
    assert c["deadline_ns"] == (60000.0 if c["kind"] == "cc" else 25000.0)
    return x + step(delay, x0 - x, v * (y0 - y) - u * (x0 - x)), y + step(
        c["deadline_ns"], y0 - y, 0.0
    )


@pytest.mark.parametrize(
    ("kind", "channels"),
    [
        ("cc", CC),
        ("pull", PULL),
        ("cc", [_pair(100, 390), _pair(2200, 2200)]),
        ("pull", [_pair(390, 820)]),
    ],
)
def test_spice_interface_contains_measurable_voltages_not_relative_errors(kind, channels):
    report = e.evaluate(kind, channels)
    for c in e.spice_cases(report):
        line, pad = _steady(c, c["state"] == "high")
        expected = dict(line_v=line, pad_v=pad)
        if c["mode"] == "loaded":
            old, new = _transient(c)
            expected.update(legacy_v=old, deadline_v=new)
        else:
            assert all(c[k] is None for k in ("line_pf", "pad_pf", "legacy_ns", "deadline_ns"))
            assert c["load_k"] == (None if c["mode"] == "open" else 0.0)
        assert c["metrics"] == pytest.approx(expected, abs=6e-10)


def test_individual_passes_do_not_certify_pair_matching():
    a, b = _pair(180, 470), _pair(220, 1200)
    for p in (a, b):
        assert e.evaluate("cc", [p, p])["passed"]
    for channels in ([a, b], [b, a]):
        r = e.evaluate("cc", channels)
        assert r["failed"] == ["cc.spread"]
        assert r["status"] == "failed" and not r["passed"]
        spread = r["gates"]["cc.spread"]
        assert spread["value"] == pytest.approx(0.16112692)
        assert {key.split(":")[0] for key in spread["cases"]} == {"ch0", "ch1"}


def test_bounds_separate_unpowered_attenuation_from_dc_short():
    r = e.evaluate("cc", [_pair(100, 390), CC[1]])
    assert set(r["failed"]) == {"ch0.loading", "ch0.short", "ch0.short_bound"}
    fault = r["gates"]["ch0.short"]
    bound = r["gates"]["ch0.short_bound"]
    assert bound["value"] > fault["value"]
    cases = {c["id"]: c for c in r["extrema"]}
    live = cases[fault["cases"][0]]
    dark = cases[bound["cases"][0]]
    assert live["metrics"]["line_v"] > 0
    assert dark["metrics"] == {"line_v": 0.0, "pad_v": 0.0}
    assert bound["value"] == pytest.approx(5.355 / (5.355 + 99))
    assert all(g["status"] == "passed" for k, g in r["gates"].items() if k.startswith("ch1."))


def test_static_success_cannot_mask_a_slow_port():
    r = e.evaluate("pull", [_pair(390, 820)])
    assert r["failed"] == ["ch0.settling"]
    assert r["gates"]["ch0.settling"]["margin"] < 0
    assert e.audit(r)


def test_audit_rejects_relabelled_forged_or_nonfinite_results():
    r = e.evaluate("pull", PULL)
    for mutation in (
        dict(passed=1),
        dict(status="failed"),
        dict(extra="ok"),
        dict(edge=math.nan),
        dict(channels=[_pair(220, 390)]),
        dict(counts=[]),
        dict(extrema=[]),
    ):
        assert not e.audit(r | mutation)
    r["extrema"][0]["metrics"]["pad_v"] += 1e-8
    assert not e.audit(r)
    with pytest.raises(ValueError):
        e.spice_cases(r)


def test_numerical_guard_and_inclusive_edge_band(monkeypatch):
    r = e.evaluate("pull", PULL)
    m = r["gates"]["ch0.high_min"]["value"]
    monkeypatch.setitem(e._FIXTURES, "pull", replace(e._FIXTURES["pull"], high_min=m + e.EDGE))
    guarded = e.evaluate("pull", PULL)
    assert guarded["unresolved"] == ["ch0.high_min"]
    assert guarded["status"] == "unresolved" and not guarded["passed"]
    assert e._gate(0.1 - e.EDGE, "<=", 0.1)["status"] == "unresolved"

    def singular(*args):
        raise np.linalg.LinAlgError

    monkeypatch.setattr(e.np.linalg, "solve", singular)
    r = e.evaluate("pull", PULL)
    assert r["status"] == "unresolved" and r["unresolved"] == ["numerical"]
    assert not r["passed"] and not r["failed"] and not r["extrema"]
    with pytest.raises(ValueError):
        e.spice_cases(r)


@pytest.mark.parametrize(("kind", "count"), [("cc", 17), ("pull", 8)])
def test_complete_symmetric_grid_preserves_offline_calibration(kind, count):
    outcomes = []
    for a, b in product(e.GRID, repeat=2):
        r = e.evaluate(kind, [_pair(a, b)] * (2 if kind == "cc" else 1))
        assert not r["unresolved"]
        outcomes.append(r["passed"])
    assert len(outcomes) == 289 and sum(outcomes) == count
