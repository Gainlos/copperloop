from pathlib import Path

import pytest

from copperloop.marginaudit import runner as r

ROOT = Path("docs/evaluation/v114")


@pytest.fixture(scope="module")
def results():
    return r.load(ROOT)["results"]


@pytest.mark.parametrize(("family", "valid", "total"), [("lever", 27, 512), ("hub", 144, 9336)])
@pytest.mark.parametrize("arm", r.t.ARMS)
def test_coverage(results, family, valid, total, arm):
    case = results[family][arm]
    assert case["feasible"] == valid and case["cases"] == total
    assert case["false_alarm"] == 0
    if arm in ("reserve", "adaptive"):
        assert case["escape"] == case["missed"] == 0
        assert case["worst"] <= 0.000001


def test_preserve_counterexample(results):
    row = results["lever"]["sample"]
    assert row["missed"] == 0 and row["over"] == 17
    choice = row["decisions"]["lever"]
    assert choice["selected"] == "L177" and choice["best"] == "L250"
    assert choice["actual"] < choice["best_mv"] < choice["measured"]


def test_active_tie(results):
    for family in results.values():
        assert family["adaptive"] == family["reserve"]


def test_witness():
    data = r.inspect(ROOT, "B06.170")
    assert len(data["observations"]) == 17
    row = data["channels"]["short"]
    assert row["observed"][0] == 3.614783 and row["actual"][0] == 3.614782
    assert data["observations"][0][1][3] == data["observations"][2][1][3]
    assert [
        i
        for i, (x, y) in enumerate(zip(row["observed"][1], row["actual"][1], strict=True))
        if x != y
    ] == [1]
    assert not data["channels"]["feed"]["selected"]


@pytest.mark.parametrize("name", ["B02.123", "L250"])
def test_case(name):
    row = r.inspect(ROOT, name)
    assert len({p for p, _ in row["observations"]}) == 17
    assert sum(v["selected"] for v in row["channels"].values()) == (7 if name == "L250" else 5)


def test_no_unknown():
    with pytest.raises(ValueError, match="case"):
        r.inspect(ROOT, "bad")


@pytest.mark.parametrize("width", [5, 7])
def test_degenerate(width):
    nominal = [0.0] * 10
    points, rows = r.t.participant.measure(nominal, width, lambda x: nominal)
    assert len(rows) == len(set(points)) == 16 and (0,) * 9 not in points


def test_bad_width():
    with pytest.raises(ValueError, match="voltage"):
        r.t.participant.measure([1], 7, None)
