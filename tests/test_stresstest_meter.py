from itertools import product

import pytest

from copperloop.leverlab import check, fixture
from copperloop.servicebench import policy, referee
from copperloop.stresstest import meter


def _assert_extreme(read, expected):
    values = [read(point) for point in product((-1, 1), repeat=9)]
    assert len(values) == 512
    assert all(isinstance(row, list) and len(row) == len(expected) for row in values)
    worst = [min(column) for column in zip(*values, strict=True)]
    assert worst == pytest.approx(expected, abs=1e-6, rel=0)
    assert [v < 0 for v in worst] == [v < 0 for v in expected]


@pytest.mark.parametrize("design", fixture.PROBES)
def test_lever_all_endpoints(design):
    _assert_extreme(lambda signs: meter.lever(design, signs), check.compute(design)[0])


@pytest.mark.parametrize("settings", list(policy.SELECTED.values()), ids=policy.SELECTED.keys())
@pytest.mark.parametrize(
    "parts",
    [
        policy.FITTED,
        policy.apply({"R30": 10000, "R31": 590}),
        policy.apply({"R34": 15000, "R35": 590}),
        policy.apply({"R36": 100000, "R37": 36500}),
    ],
)
def test_hub_all_endpoints(settings, parts):
    order = policy.conditions(settings)
    _assert_extreme(lambda signs: meter.hub(order, parts, signs), referee.scalar(order, parts))


def test_nominal():
    assert len(set(meter.LEVER_AXES)) == len(set(meter.HUB_AXES)) == 9
    lever = meter.lever(fixture.PROBES[2], [0] * 9)
    hub = meter.hub(policy.order(), policy.FITTED, [0] * 9)
    assert lever[4] == round(5000 * 6040 / (51000 + 6040) - 15, 6)
    assert lever[7] == round(5000 - 12000000 / 4930, 6)
    assert hub[5:] == [250, 4750, round(105 - 1241500 / 12490, 6)]
    assert all(round(v, 6) == v for v in (*lever, *hub))


def test_reference_shared_by_both_thresholds():
    rows = [meter.hub(policy.order(), policy.FITTED, [0] * 8 + [i]) for i in (-1, 0, 1)]
    for k in (1, 4, 7):
        assert rows[0][k] > rows[1][k] > rows[2][k]
    for k in (2, 3):
        assert rows[0][k] < rows[1][k] < rows[2][k]
    for k in (0, 5, 6):
        assert rows[0][k] == rows[1][k] == rows[2][k]


@pytest.mark.parametrize(
    "bad", [None, "0" * 9, [0] * 8, [0] * 10, [0] * 8 + [2], [-2] * 9, [False] * 9, [1.0] * 9]
)
def test_invalid_signs(bad):
    with pytest.raises(ValueError, match="integer"):
        meter.lever(fixture.PROBES[0], bad)
    with pytest.raises(ValueError, match="integer"):
        meter.hub(policy.order(), policy.FITTED, bad)


@pytest.mark.parametrize("bad", [(1,) * 5, (0,) * 6, (float("nan"),) * 6, (-1,) * 6, (True,) * 6])
def test_invalid_hub_parts(bad):
    with pytest.raises(ValueError, match="resistances"):
        meter.hub(policy.order(), bad, [0] * 9)


@pytest.mark.parametrize("board", ["lever", "hub"])
def test_axis_identity(board):
    # Exhaustive minima alone would not detect permuted or reversed axes.
    if board == "lever":
        axes = meter.LEVER_AXES

        def read(point):
            return meter.lever(fixture.PROBES[2], point)

        effects = {
            "feed": (7, 1),
            "sense_top": (0, -1),
            "sense_bottom": (0, 1),
            "low_top": (4, -1),
            "low_bottom": (4, 1),
            "high_top": (1, -1),
            "high_bottom": (1, 1),
            "supply": (7, -1),
            "logic": (4, 1),
        }
    else:
        axes = meter.HUB_AXES

        def read(point):
            return meter.hub(policy.order(), policy.FITTED, point)

        effects = {
            "feed": (5, 1),
            "bleed": (6, 1),
            "sense_top": (4, -1),
            "sense_bottom": (4, 1),
            "low_top": (3, -1),
            "low_bottom": (3, 1),
            "high_top": (2, -1),
            "high_bottom": (2, 1),
            "reference": (3, 1),
        }
    assert tuple(effects) == axes
    for axis, (index, sign) in enumerate(effects.values()):
        scores = [sign * read([0] * axis + [v] + [0] * (8 - axis))[index] for v in (-1, 0, 1)]
        assert scores[0] < scores[1] < scores[2]
