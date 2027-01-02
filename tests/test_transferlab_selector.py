"""Independent checks of the public participant's static and transient estimates."""

import json
import math
from itertools import product

import numpy as np
import pytest

from copperloop.transferlab import contract, selector


def _modal_residual(source, series, tail, line_pf, port_pf, deadline):
    # Solve the physical two-node KCL system in energy coordinates, independently
    # of the selector's left-endpoint comparison bound.
    g = np.array([[1 / source + 1 / series, -1 / series], [-1 / series, 1 / series + 1 / tail]])
    root = np.sqrt([line_pf, port_pf])
    rates, modes = np.linalg.eigh(g / np.outer(root, root))
    jump = np.linalg.solve(g, [1 / source, 0])
    times = [1.25 * math.log(10) * source * line_pf, deadline]
    coefficients = modes * (modes.T @ (root * jump))
    return (coefficients * np.exp(-np.outer(times, rates))).sum(axis=1) / (root * jump)


@pytest.mark.parametrize("kind", ["cc", "pull"])
def test_worst_estimates_bound_modal_solution_across_public_endpoints(kind):
    result = selector.choose(kind)
    part = result["channels"][0]
    cc = kind == "cc"
    drivers = (10, 22, 56) if cc else (0.02, 0.08)
    loads = (2000, 10000) if cc else (1000, 4700)
    monitor_caps = (10, 50) if cc else (10, 40)
    deadline = 60000 if cc else 25000
    high, low, swing, lines, ports = [], [], [], [], []
    for driver, load, old_tol, rs_tol, rt_tol in product(
        drivers, loads, (0.95, 1.05), (0.99, 1.01), (0.99, 1.01)
    ):
        old = (5.1 if cc else 10) * old_tol
        series = part["series_k"] * rs_tol
        tail = 1 / (1 / load + 1 / (part["shunt_k"] * rt_tol))
        # Direct nodal solutions with source and ground conductances for each state.
        if cc:
            states = ((1 / driver, 1 / old), (0, 1 / old))
        else:
            states = ((1 / old, 0), (1 / old, 1 / driver))
        unloaded = states[0][0] / sum(states[0])
        outputs = []
        for supply, ground in states:
            matrix = [
                [supply + ground + 1 / series, -1 / series],
                [-1 / series, 1 / series + 1 / tail],
            ]
            outputs.append(np.linalg.solve(matrix, [supply, 0])[1])
            source = 1 / (supply + ground)
            for cl, cp in product((10, 50), monitor_caps):
                case = (source, series, tail, cl, cp, deadline)
                exact = _modal_residual(*case)
                upper = selector._bounds(*case)
                assert all(0 <= r <= u + 1e-12 for r, u in zip(exact, upper, strict=True))
                lines.append(upper[0])
                ports.append(upper[1])
        high.append(outputs[0] / unloaded)
        low.append(outputs[1] / unloaded)
        swing.append(outputs[0] - outputs[1])
    pick = result["stats"]["selection"]
    assert len(ports) == pick["checks_per_branch"] == (384 if cc else 256)
    metrics = pick["estimates"]
    for name, value in (
        ("line_residual_upper", max(lines)),
        ("port_residual_upper", max(ports)),
        ("high_min", min(high)),
        ("high_max", max(high)),
        ("low_max", max(low)),
        ("min_swing_supply", min(swing)),
    ):
        assert metrics[name] == pytest.approx(value, abs=1e-9)
    assert metrics["short_loss"] <= (0.03 if cc else 0.05)
    assert metrics["open_loss"] <= metrics["normal_loss"] <= (0.01 if cc else 0.025)
    assert max(lines) <= 0.10 and max(ports) <= 0.05
    assert min(high) >= (0.66 if cc else 0.50) and max(high) <= (0.85 if cc else 0.72)
    assert max(low) <= 0.01 and min(swing) >= (0.05 if cc else 0.45)
    if cc:
        assert max(high) - min(high) <= 0.09


def test_equal_diagonal_rates_use_finite_convolution_limit():
    case = (7, 127, 7, 40, 40, 800)
    bound = selector._bounds(*case)
    assert np.isfinite(bound).all()
    assert (_modal_residual(*case) <= np.array(bound) + 1e-12).all()


@pytest.mark.parametrize("kind", ["cc", "pull"])
def test_budget_is_per_ordered_pair_and_results_follow_the_catalogue(kind, monkeypatch):
    full = selector.choose(kind)
    assert full == json.loads(json.dumps(full, allow_nan=False))
    assert full["stats"]["scope"] == "public_development"
    assert len(full["channels"]) == (2 if kind == "cc" else 1)
    chosen = full["channels"][0]
    if kind == "cc":
        assert chosen == full["channels"][1] and chosen is not full["channels"][1]
    for limit in (0, 1, 150, 288, 289, 400):
        response = selector.choose(kind, limit)
        stats = response["stats"]
        assert (
            stats["used"] == min(limit, 289) == sum(stats["rejected"].values()) + stats["feasible"]
        )
        assert stats["complete"] == (limit >= 289)
        if limit == 0:
            assert response["channels"] is None and stats["status"] == "budget_exhausted"
        elif limit >= 289:
            assert response["channels"] == full["channels"]
    monkeypatch.setattr(contract, "GRID", tuple(reversed(contract.GRID)))
    assert selector.choose(kind)["channels"] == full["channels"]
    monkeypatch.setattr(
        contract, "GRID", tuple(v for v in contract.GRID if v not in chosen.values())
    )
    revised = selector.choose(kind)["channels"][0]
    assert not (set(chosen.values()) & set(revised.values()))
    monkeypatch.setattr(contract, "GRID", (100,))
    trial = selector.choose(kind)
    assert trial["channels"] is None and trial["stats"]["status"] == "no_robust_pair"


@pytest.mark.parametrize("kind,budget", [("other", 10), ("cc", -1), ("pull", True), ("cc", 1.5)])
def test_invalid_request(kind, budget):
    with pytest.raises(ValueError):
        selector.choose(kind, budget)
