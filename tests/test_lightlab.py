import shutil
from pathlib import Path

import numpy as np
import pytest

from copperloop.lightlab import readback as r
from copperloop.lightlab import runner, search, stock

ROOT = Path("docs/evaluation/v92")


def test_receipt():
    summary = runner.verify(ROOT)
    assert summary["space"] == 576 * 1776 * 3
    assert summary["finalists"] == 2
    attempts = summary["outcomes"]
    assert attempts["fixed"]["typical"] == ["hot", "slope"]
    assert attempts["nominal"]["typical"] == []
    assert attempts["nominal"]["stress"] == ["tail"]
    for k in ("joint", "alternative1"):
        assert attempts[k]["stress"] == []
        assert 45 < attempts[k]["ma"][0][0] < 45.2


@pytest.mark.parametrize(
    "what", ["measurements.json", "palette.json", "study.json", "PLAN.md", "designs.json"]
)
def test_locked(tmp_path, what):
    shutil.copytree(ROOT, tmp_path / "s")
    with (tmp_path / "s" / what).open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError):
        runner.load(tmp_path / "s")


@pytest.mark.parametrize("kind", stock.MODES)
def test_thevenin_against_full_nodal_equations(kind):
    # Include room and heated measurements in the rejected families too.
    b = next(stock.branches(kind))
    tail = ("fixed", 2230, 560)
    graph = stock.connect(tail, b, 0.5)
    for t in (25, 90):
        v = r.solve(graph, t, True, r.corners())["ctrl"]
        _, lo, hi, _ = search.forecast(b, t)
        assert (v.min(), v.max()) == pytest.approx((lo, hi), abs=1e-10)
        assert np.isfinite(v).all()


@pytest.mark.parametrize(
    "part", ["U2", "U3", "U4", "J4", "D1", "R9", "R10", "R11", "R13", "TH1", "L1"]
)
def test_connection_tampering(part):
    graph = runner.load(ROOT)[0]["circuits"]["joint"]
    graph[part]["nets"][0] = "SWAP"
    with pytest.raises(ValueError):
        r.evaluate(graph)


def test_changed_material_is_measured():
    graph = runner.load(ROOT)[0]["circuits"]["joint"]
    graph["R10"]["mpn"] = stock.SHUNTS[1.0]
    assert "cold" in r.evaluate(graph)["failures"]


def test_witness():
    items, obs = runner.load(ROOT)
    for arm, row in obs.items():
        for check in row["endpoints"]["readings"]:
            signs = r.corners()[:, check["witness"]]
            pair = r.solve(items["circuits"][arm], check["temp"], check["brake"], signs)
            assert pair["current"] == pytest.approx(check["current"], abs=1e-7)
