import gzip
from pathlib import Path

import pytest

from copperloop.blind.workorder import digest, parse
from copperloop.leverlab import check, fixture, model, runner

ROOT = Path("docs/evaluation/v88")


def test_grid_and_sources():
    meta = runner.load(ROOT)
    assert meta["driver"] == digest(Path("ci/leverlab.py").read_bytes())
    assert len(meta["source"]["files"]) == 14 and len(meta["source"]["parts"]) == 11
    assert meta["zip"] == fixture.ZIP and meta["context"] == fixture.CONTEXT
    assert check.sweep() == meta["grid"]
    assert meta["grid"]["passed"] == 27
    assert meta["grid"]["conditions"] == 2**21
    assert [t["failures"] for t in meta["controls"]] == [
        ["pressed_high", "contact", "power"],
        ["contact"],
        [],
        [],
        ["pressed_low"],
    ]


def test_current_rejects_a_correct_logic_state():
    outcome = runner.inspect((2230, 22000, 6040))
    assert outcome["failures"] == ["contact"]
    assert outcome["reserves"]["contact"] == pytest.approx(5000 - 12.6e6 / (2230 * 0.99))
    assert all(v > 0 for k, v in outcome["reserves"].items() if k != "contact")
    assert len(outcome["parts"]) == 7


@pytest.mark.parametrize("design", [(1000, 22000, 6040), (4930, 1600, 11500), (6040, 82000, 0)])
def test_wrong_catalogue(design):
    with pytest.raises(ValueError):
        model.measure(design)


@pytest.mark.parametrize("field", ["solver", "current", "voltage", "design", "drop", "swap"])
def test_forged_witness(field):
    data = parse(gzip.decompress((ROOT / "grid.json.gz").read_bytes()))
    test = data["measurements"][1]
    first = test["groups"][0]
    if field == "solver":
        first["deck"] = "bad"
    if field == "current":
        first["nano"][0][4] += 5
    if field == "voltage":
        first["nano"][1][0] -= 5
    if field == "design":
        test["design"][0] = 6040
    if field == "drop":
        test["groups"].pop()
    if field == "swap":
        test["groups"].reverse()
    with pytest.raises(ValueError):
        check.simulate(data)


def test_wrong_corner_and_guard():
    values, raw = check.compute((6040, 51000, 11500))
    assert model.failed(values) == []
    assert raw.shape == (4, 1024, 5)
    assert max(abs(raw[:, 4::8, 4].ravel())) == 0
    assert (raw[:, 7::8, 4] < 0).all()
    assert (raw[:, 5::8, 0] == 0).all()
    with pytest.raises(ValueError):
        check.close([-0.000001], [0.0])
    with pytest.raises(ValueError):
        check.close(values, [v + 0.1 for v in values])
