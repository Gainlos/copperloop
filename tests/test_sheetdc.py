"""Analytic DC calibration independent of any external score."""

import numpy as np
import pytest
from shapely import Point, box

from copperloop.sheetdc import shapes, solver


def graph(*links, ports=None):
    a, b, g = map(np.asarray, zip(*links, strict=True))
    pins = {"A": 0, "B": 1} if ports is None else ports
    return solver.network(int(max(a.max(), b.max())) + 1, a, b, g, pins, "A", "B")


def test_series_parallel():
    p = dict(A=0, B=1, T=2)
    result = graph((0, 2, 0.5), (2, 1, 0.2), (1, 0, 1 / 7), (3, 4, 1), ports=p)
    assert result["mv"] == dict(A=3.5, B=0, T=2.5)
    assert result["islands"] == 1 and result["active"] == 3
    assert result["kcl_na"] < 0.001 and result["power_error_nw"] < 0.001
    # A third branch reduces resistance. Sensing a shared trace adds series voltage.
    assert graph((0, 1, 0.5), (0, 1, 0.2), (0, 1, 0.3))["mv"]["A"] == 1
    assert graph((0, 2, 0.5), (2, 1, 0.2), ports=p)["mv"]["T"] == 5


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_nonpassive(bad):
    with pytest.raises(ValueError, match="conductance"):
        graph((0, 1, bad))


def test_open():
    with pytest.raises(ValueError, match="open"):
        graph((0, 2, 1), (1, 3, 1))
    with pytest.raises(ValueError, match="open"):
        graph((0, 1, 1), (2, 3, 1), ports=dict(A=0, B=1, probe=3))


@pytest.mark.parametrize(
    ("pitch", "thick", "w"), [(0.1, 0.035, 2), (0.05, 0.018, 1), (0.025, 0.07, 0.5)]
)
def test_analytic_strip(pitch, thick, w):
    p = shapes.Card({"F.Cu": (thick / 2, thick)})
    strip = p.metal["X"]
    strip.films["F.Cu"] = box(0, 0, 10, w)
    strip.pads = {"A": box(0, 0, pitch, w), "B": box(10 - pitch, 0, 10, w)}
    for shift in (0.25, 0.75):
        x = solver.mesh(p, "X", ["A", "B"], pitch, shift)
        result = solver.network(*x, "A", "B")
        # Voltage applied at the centres of the two end columns.
        assert result["mv"]["A"] == pytest.approx(0.0175 * (10 - pitch) / (w * thick), abs=1e-8)
        assert result["kcl_na"] < 0.01
        rev = solver.network(*x, "B", "A")
        assert rev["mv"]["B"] == pytest.approx(result["mv"]["A"], abs=1e-9)


def test_barrel():
    from math import pi

    card = shapes.Card({"F.Cu": (0.02, 0.04), "In1.Cu": (0.30, 0.02), "B.Cu": (1.58, 0.04)})
    disk = Point(0, 0).buffer(0.6)
    m = card.metal["via"]
    m.films = dict.fromkeys(card.planes, disk)
    m.holes = [shapes.Bore((0, 0), 0.4, 1.2)]
    for plating in (0.01, 0.02):
        args = solver.mesh(card, "via", [], 0.05, 0.5, plating=plating)
        p = solver.network(*args[:-1], {"A": 0, "B": 2, "mid": 1}, "A", "B")
        assert p["mv"]["A"] == pytest.approx(0.0175 * 1.56 / (pi * 0.4 * plating))
        assert p["mv"]["mid"] == pytest.approx(0.0175 * 1.28 / (pi * 0.4 * plating))


def test_grid_disconnect():
    card = shapes.Card({"F.Cu": (0.02, 0.04)})
    m = card.metal["X"]
    m.pads = dict(A=box(0, 0, 1, 1), B=box(5, 0, 6, 1))
    m.films["F.Cu"] = box(0, 0, 2, 1).union(box(3, 0, 6, 1))
    with pytest.raises(ValueError, match="open_port"):
        solver.solve(card, "X", ["A", "B"], 100, 0.5, False)


def study():
    from pathlib import Path

    from copperloop.sheetdc import audit

    return audit.load(Path(__file__).resolve().parents[1] / "docs/evaluation/v76")


def test_study():
    from copperloop.sheetdc.dashboard import render

    data = study()
    s = data["summary"]
    assert s["unique"] == 84 and s["open_detected"] == 12
    values = s["models"]
    for contact in ("full", "local"):
        a, b, c, d = (
            values[k][contact]["all"] for k in ("direct", "far_high", "local_low", "single_return")
        )
        assert a["bias_ma"][1] < c["bias_ma"][0] < c["bias_ma"][1] < b["bias_ma"][0]
        assert d["resistance"]["return_mohm"][0] > a["resistance"]["return_mohm"][1]
        assert all(not v["alert"] for v in (a, b, c, d))
    assert "不可测" in render(data) and "__PAYLOAD__" not in render(data)


@pytest.mark.parametrize(
    "mut", ["kcl", "swap", "score", "open", "cache", "stale", "solver", "missing", "fork"]
)
def test_no_fake_data(mut):
    from copperloop.sheetdc import audit

    data = study()["data"]
    rows = data["cases"]
    t = rows[0]["observations"][0]
    c = data["cache"]
    key = t["keys"]["SENSE"]
    if mut == "kcl":
        c[key]["kcl_na"] = -1
    if mut == "swap":
        t["keys"]["SENSE"] = t["keys"]["VOUT"]
    if mut == "score":
        t["values"]["loop_mohm"] = 123
    if mut == "open":
        rows[-1]["native"]["unconnected"] = 0
    if mut == "cache":
        c[key + "a"] = c[key]
    if mut == "stale":
        t["phase"] = 0.6
    if mut == "solver":
        c[key]["mv"]["U2.4"] = 8.0
    if mut == "missing":
        rows[1]["observations"].pop()
    if mut == "fork":
        rows[0]["observations"][1]["keys"]["SENSE"] = key
    with pytest.raises(ValueError):
        audit.summary(data)
