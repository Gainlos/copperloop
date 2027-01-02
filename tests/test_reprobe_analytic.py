"""Synthetic passive fixtures only. No projects, files or external engines."""

import json
from copy import deepcopy
from itertools import product

import numpy as np
import pytest

from copperloop.reprobe import analytic

CLOCK = {
    "wait_ns": 8000,
    "window_ns": 24000,
    "gap_ns": 2000,
    "reads": 2,
    "ron_k": 1,
    "hold_pf": 8,
}
BASE = {
    "cc": {"series_k": 220, "shunt_k": 1200},
    "pull": {"series_k": 270, "shunt_k": 560},
}


def _cases(kind, schedule):
    """Independent endpoint enumeration using decimal literals."""
    cc = kind == "cc"
    axes = {
        "line_k": (4.845, 5.355) if cc else (9.5, 10.5),
        "driver_k": (10.0, 22.0, 56.0) if cc else (0.02, 0.08),
        "series_k": (217.8, 222.2) if cc else (267.3, 272.7),
        "shunt_k": (1188.0, 1212.0) if cc else (554.4, 565.6),
        "load_k": (2000.0, 10000.0) if cc else (1000.0, 4700.0),
        "line_pf": (10.0, 50.0),
        "pad_pf": (10.0, 50.0) if cc else (10.0, 40.0),
        "after": ("high", "low"),
        "pre": (0, 1),
    }
    for point in product(*axes.values()):
        yield {
            "kind": kind,
            **dict(zip(axes, point, strict=True)),
            "schedule": schedule,
            "samples": [[0.0, 0.0, 0.0] for _ in range(schedule["reads"])],
        }


def _equilibrium(c, high):
    cc = c["kind"] == "cc"
    driver = 1 / c["driver_k"] if cc == high else 0
    bias, bridge = 1 / c["line_k"], 1 / c["series_k"]
    g = np.array(
        [[bias + bridge + driver, -bridge], [-bridge, bridge + 1 / c["shunt_k"] + 1 / c["load_k"]]]
    )
    return np.linalg.solve(g, [driver if cc else bias, 0])


def _metrics(c, samples):
    upper, lower = _equilibrium(c, True), _equilibrium(c, False)
    line, port = upper if c["after"] == "high" else lower
    ls, ps = upper - lower
    return {
        "error": abs(samples[-1][2] - port) / ps,
        "kick": max(abs(sample[0] - line) for sample in samples) / ls,
    }


@pytest.mark.parametrize("kind,n", [("cc", 768), ("pull", 512)])
def test_exhaustive_decimal_replay_uses_opposite_equilibrium_and_local_swing(kind, n):
    result = analytic.assess(kind, BASE[kind], CLOCK)
    assert result["trials"] == n
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    # Recompute every trial with independent Decimal state equations, not only
    # the reported witnesses. Check each batch sample and both extrema.
    corners = analytic._corners(kind, BASE[kind])
    steady, _, delta = analytic._simulate(kind, corners, CLOCK)
    observed = (steady[None, :, :, None] + delta).transpose(1, 3, 0, 2).reshape(n, 2, 3)
    maxima = {"error": (-1, None), "kick": (-1, None)}
    replay = []
    for c in _cases(kind, CLOCK):
        samples = analytic.scalar(c)
        replay.append(samples)
        for key, value in _metrics(c, samples).items():
            if value > maxima[key][0]:
                maxima[key] = value, c
    assert len(replay) == n
    np.testing.assert_allclose(observed, replay, rtol=1e-12, atol=1e-14)
    for key, (expected, witness) in maxima.items():
        assert result["max_" + key] == pytest.approx(expected, abs=2e-13, rel=1e-12)
        case = result["witnesses"][key]
        assert case == witness | {"samples": case["samples"]}
        np.testing.assert_allclose(case["samples"], analytic.scalar(case), rtol=1e-12, atol=1e-14)


@pytest.mark.parametrize("kind", ["pull", "cc"])
@pytest.mark.parametrize(
    "values",
    [
        (100, 2200, 1000, 1000, 1, 100, 10),
        (2200, 100, 200000, 200000, 2, 1, 1),
        (2200, 2200, 1000, 200000, 2, 100, 10),
        (100, 100, 200000, 1000, 2, 1, 1),
    ],
)
def test_schedule_boundaries_and_stiff_modes(kind, values):
    x, y, wait, window, reads, hold, ron = values
    design = {"series_k": x, "shunt_k": y}
    clock = dict(
        CLOCK, wait_ns=wait, window_ns=window, reads=reads, hold_pf=hold, ron_k=ron, gap_ns=200000
    )
    result = analytic.assess(kind, design, clock)
    for key, c in result["witnesses"].items():
        saved = deepcopy(c)
        expected = analytic.scalar(c)
        assert c == saved
        assert len(expected) == reads
        np.testing.assert_allclose(c["samples"], expected, rtol=2e-12, atol=1e-14)
        assert result["max_" + key] == pytest.approx(
            _metrics(c, expected)[key], abs=2e-13, rel=1e-12
        )
        c["samples"] = [[1, 0, 1] for _ in expected]
        assert analytic.scalar(c) == expected


def test_discarded_first_read_still_counts_for_kick_and_the_gap_retains_h():
    result = analytic.assess("cc", BASE["cc"], CLOCK)
    case = result["witnesses"]["kick"]
    first, second = case["samples"]
    assert _metrics(case, [first])["kick"] > _metrics(case, [second])["kick"]
    changed = deepcopy(case)
    changed["schedule"]["gap_ns"] = 100000
    later = analytic.scalar(changed)
    assert later[0] == analytic.scalar(case)[0] and later[1] != analytic.scalar(case)[1]
    once = analytic.assess("cc", BASE["cc"], dict(CLOCK, reads=1))
    assert once["max_kick"] == result["max_kick"]
    assert once["max_error"] > result["max_error"]
    another = analytic.assess("cc", BASE["cc"], dict(CLOCK, reads=1, gap_ns=200000))
    for key in ("max_error", "max_kick"):
        assert once[key] == another[key]


@pytest.mark.parametrize(
    "bad",
    [
        {"reads": True},
        {"reads": 0},
        {"reads": 3},
        {"wait_ns": 999},
        {"window_ns": 200001},
        {"gap_ns": False},
        {"gap_ns": 1000.0},
        {"hold_pf": 101},
        {"ron_k": 0},
        {"unknown": 0},
    ],
)
def test_bad_schedule(bad):
    with pytest.raises(ValueError):
        analytic.assess("cc", BASE["cc"], CLOCK | bad)


@pytest.mark.parametrize(
    "kind,design",
    [
        ("unknown", BASE["cc"]),
        ("cc", {"series_k": 220}),
        ("pull", dict(BASE["pull"], extra=0)),
        ("cc", dict(BASE["cc"], series_k=220.0)),
        ("pull", dict(BASE["pull"], shunt_k=True)),
        ("pull", dict(BASE["pull"], series_k=201)),
    ],
)
def test_invalid_design(kind, design):
    with pytest.raises(ValueError):
        analytic.assess(kind, design, CLOCK)


@pytest.mark.parametrize(
    "patch",
    [
        {"kind": "no"},
        {"after": True},
        {"line_k": False},
        {"series_k": 220.0},
        {"line_pf": 20},
        {"driver_k": 0.02},
        {"pad_pf": 40},
        {"load_k": 0},
        {"pre": True},
        {"pre": 2},
        {"pre": 0.0},
        {"unexpected": None},
        {"samples": []},
        {"samples": [[0, 0, 0], [0, 0, True]]},
        {"samples": [[0, 0, 0], [0, 0, float("nan")]]},
    ],
)
def test_scalar_rejects_invalid_witness(patch):
    with pytest.raises(ValueError):
        analytic.scalar(next(_cases("cc", CLOCK)) | patch)
