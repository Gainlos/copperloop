"""Synthetic, non-catalogue circuit. Check every state against a nodal calculation."""

import importlib.util
from itertools import product
from pathlib import Path

import numpy as np
import pytest

from copperloop.sampling.predictor import estimate

SYNTHETIC = {
    "fixture": {
        "driver": [0.4, 1.4],
        "legacy_k": [60, 200],
        "adc_k": [600, 1200],
        "adc_pf": [35, 75],
        "residual": 0.001,
        "adc_error": 0.004,
        "min_high": 0.6,
        "max_high": 0.99,
        "decoded_gap": 0.2,
        "fault_ua": 80,
        "legacy_shift": 0.02,
    },
    "res_scale": [0.97, 1.03],
    "cap_scale": [0.90, 1.10],
    "supply_v": [2.7, 4.1],
}
WINDOW = {"hold_pf": 100, "ron_k": 10, "wait_us": 3, "window_us": 1, "gap_us": 7, "reads": 1}
PARTS = [80, 130, 160, 240]


@pytest.fixture(scope="module")
def planner():
    # Only load the standalone participant, without importing the host package.
    path = Path(__file__).resolve().parents[1] / "src/copperloop/multiplex/planner.py"
    spec = importlib.util.spec_from_file_location("public_planner", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def brute(spec, design, extra, sched):
    """Stamp full circuits in physical volts. Integrate each 2x2 system by eigendecomposition."""
    f = spec["fixture"]
    axes = [
        f["driver"],
        f["driver"],
        f["legacy_k"],
        f["legacy_k"],
        *[spec["res_scale"]] * 3,
        f["adc_k"],
        f["adc_pf"],
        spec["cap_scale"],
        spec["supply_v"],
    ]
    corners = np.array(list(product(*axes)), float)
    da, db, la, lb, ka, kb, kx, adc, adc_c, kc, supply = corners.T
    n = len(corners)
    shape, a, b, x, cap = design
    size = 3 if shape == "shunt" else 4
    port = size - 1
    g = np.zeros((n, size, size))
    g[:, 0, 0] = 1 / da + 1 / la
    g[:, 1, 1] = 1 / db + 1 / lb
    g[:, port, port] = 1 / adc
    for i, r in ((0, a * ka), (1, b * kb)):
        g[:, i, i] += 1 / r
        g[:, 2, 2] += 1 / r
        g[:, i, 2] = g[:, 2, i] = -1 / r
    g[:, 2, 2] += 1 / (x * kx)
    if size == 4:
        g[:, 3, 3] += 1 / (x * kx)
        g[:, 2, 3] = g[:, 3, 2] = -1 / (x * kx)
    currents = np.zeros((n, size, 5))
    currents[:, 0, :4] = (supply / da)[:, None] * [0, 0, 1, 1]
    currents[:, 1, :4] = (supply / db)[:, None] * [0, 1, 0, 1]
    currents[:, port, 4] = 1
    solved = np.linalg.solve(g, currents)[:, port, :]
    volts = solved[:, :4]
    z = solved[:, 4]
    cp = (cap * kc + adc_c + extra) / 1000
    ch = sched["hold_pf"] / 1000
    k = 1 / sched["ron_k"]
    # Symmetric coordinates (sqrt(Cp) P, sqrt(Ch) H) for a Hermitian eigensolver.
    mat = np.zeros((n, 2, 2))
    mat[:, 0, 0] = -(k + 1 / z) / cp
    mat[:, 1, 1] = -k / ch
    mat[:, 0, 1] = mat[:, 1, 0] = k / np.sqrt(cp * ch)
    vals, basis = np.linalg.eigh(mat)
    evolve = (basis * np.exp(vals[:, None, :] * sched["window_us"])) @ basis.transpose(0, 2, 1)
    before, after, pre = np.array(list(product(range(4), range(4), range(2)))).T
    start = (volts[:, before] - volts[:, after]) * np.exp(-sched["wait_us"] / (z * cp))[:, None]
    held = supply[:, None] * pre - volts[:, after]
    state = np.stack([start * np.sqrt(cp[:, None]), held * np.sqrt(ch)], axis=1)
    sampled = evolve @ state
    if sched["reads"] == 2:
        sampled[:, 0] *= np.exp(-sched["gap_us"] / (z * cp))[:, None]
        sampled = evolve @ sampled
    error = np.abs(sampled[:, 1] / np.sqrt(ch) / supply[:, None])
    assert error.shape == (2048, 32)
    return float(error.max())


@pytest.mark.parametrize("shape", ["isolated", "shunt"])
@pytest.mark.parametrize(
    "change,extra",
    [
        ({}, 0),
        ({"reads": 2}, 41),
        ({"reads": 2, "window_us": 17, "ron_k": 1, "hold_pf": 1, "wait_us": 33}, 10),
        ({"window_us": 3, "ron_k": 4, "hold_pf": 63, "wait_us": 150}, 48),
    ],
)
def test_all_corners_all_stimuli(planner, shape, change, extra):
    sched = WINDOW | change
    design = [shape, *PARTS]
    actual = estimate(planner, SYNTHETIC, design, extra, sched)
    assert type(actual) is float
    assert actual == pytest.approx(brute(SYNTHETIC, design, extra, sched), abs=1e-14, rel=2e-12)


def test_gap_used_only_between_tracks_and_ron_is_finite(planner):
    def run(**values):
        return estimate(planner, SYNTHETIC, ["shunt", *PARTS], 4, WINDOW | values)

    assert run(gap_us=1) == run(gap_us=50)
    assert run(reads=2, gap_us=50) < run(reads=2, gap_us=1) < run()
    assert run(ron_k=1) < run(ron_k=10)


@pytest.mark.parametrize(
    "bad",
    [
        {"reads": True},
        {"reads": 3},
        {"wait_us": 0},
        {"window_us": 1.0},
        {"ron_k": 11},
        {"hold_pf": 101},
        {"gap_us": 0},
        {"other": 1},
    ],
)
def test_invalid_schedule_is_rejected(planner, bad):
    with pytest.raises(ValueError, match="schedule"):
        estimate(planner, SYNTHETIC, ["isolated", *PARTS], 0, WINDOW | bad)
