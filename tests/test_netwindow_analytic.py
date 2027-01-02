from itertools import product

import pytest

from copperloop.leverlab import check, fixture
from copperloop.netwindow import analytic

ORIGINAL = ("V5", "GND", "V5")
DESIGN = (4930, 51000, 10700)
COUNTS = {
    ("V5", "GND", "V5"): 27,
    ("V5", "GND", "V12"): 17,
    ("V5", "LOW", "V5"): 1,
    ("V5", "LOW", "V12"): 0,
    ("HIGH", "GND", "V5"): 103,
    ("HIGH", "GND", "V12"): 95,
    ("HIGH", "LOW", "V5"): 12,
    ("HIGH", "LOW", "V12"): 8,
    ("V12", "GND", "V5"): 3,
    ("V12", "GND", "V12"): 2,
    ("V12", "LOW", "V5"): 0,
    ("V12", "LOW", "V12"): 0,
}


def test_unchanged_pinout_matches_all_prior_designs():
    for design in product(*fixture.DOMAINS):
        actual = analytic.evaluate(design, *ORIGINAL)
        assert actual == check.compute(design)[0]
        assert len(actual) == len(fixture.LABELS) and all(type(x) is float for x in actual)


@pytest.mark.parametrize(("topology", "count"), COUNTS.items())
def test_feasible_counts(topology, count):
    feasible = [
        design
        for design in product(*fixture.DOMAINS)
        if min(analytic.evaluate(design, *topology)) >= 0
    ]
    assert len(feasible) == count
    if count == 1:
        assert feasible == [(4930, 82000, 51000)]


def test_loading_changes_verdict_without_changing_resistors():
    original = analytic.evaluate(DESIGN, *ORIGINAL)
    tied = analytic.evaluate(DESIGN, "V5", "LOW", "V5")
    assert min(original) > 0
    assert tied[0] < 0 and tied[2] < 0
    assert original[7] == tied[7]


@pytest.mark.parametrize(("source", "drain", "high"), COUNTS)
def test_nominal_kirchhoff_laws(source, drain, high):
    # Recover both thresholds from different observable contact states.
    measured = analytic.sample(DESIGN, source, drain, high, [0] * 9)
    low = (measured[4] + 15) / 1000
    upper = 12 * 11500 / (4930 + 23000) - (measured[3] + 15) / 1000
    voltage = {"V5": 5, "V12": 12, "LOW": low, "HIGH": upper, "GND": 0}
    i4 = (voltage[source] - low) / 51000
    i5 = low / 6040
    i6 = (voltage[high] - upper) / 10700
    i7 = (upper - voltage[drain]) / 6040
    assert i4 + (i7 if drain == "LOW" else 0) == pytest.approx(i5, abs=1e-12, rel=0)
    assert i7 + (i4 if source == "HIGH" else 0) == pytest.approx(i6, abs=1e-12, rel=0)


def test_shared_supply_tracks_both_inputs():
    topo = ("V12", "GND", "V12")
    lo = analytic.sample(DESIGN, *topo, [0] * 7 + [-1, -1])
    assert lo == analytic.sample(DESIGN, *topo, [0] * 7 + [-1, 1])
    hi = analytic.sample(DESIGN, *topo, [0] * 7 + [1, -1])
    assert hi[4] > lo[4] and hi[7] < lo[7]


def test_tolerance_witness():
    topology = ("HIGH", "LOW", "V12")
    points = (analytic.sample(DESIGN, *topology, s) for s in product((-1, 1), repeat=9))
    assert [min(column) for column in zip(*points, strict=True)] == analytic.evaluate(
        DESIGN, *topology
    )


@pytest.mark.parametrize(
    "design",
    [
        [4930, 51000],
        (4930, 51000, 10700, 1),
        (4930.0, 51000, 10700),
        (4930, 51000.0, 10700),
        (4930, 51000, True),
        (4930, 51000, 1600),
        (82000, 51000, 10700),
        (4930, "51000", 10700),
        None,
        {4930, 51000, 10700},
    ],
)
def test_reject_bad_resistors(design):
    with pytest.raises(ValueError, match="inventory"):
        analytic.evaluate(design, *ORIGINAL)


@pytest.mark.parametrize(
    "wiring",
    [
        ("LOW", "GND", "V5"),
        ("V5", "HIGH", "V12"),
        ("V12", "GND", "LOW"),
        ("V5", "GND", 5),
        ("V5", False, "V12"),
        ([], "LOW", "V5"),
    ],
)
def test_reject_bad_wiring(wiring):
    with pytest.raises(ValueError, match="terminal"):
        analytic.evaluate(DESIGN, *wiring)


@pytest.mark.parametrize("s", [[False] * 9, [1.0] * 9, [2] * 9, [0] * 8, [0] * 10, None])
def test_reject_bad_point(s):
    with pytest.raises(ValueError, match="settings"):
        analytic.sample(DESIGN, *ORIGINAL, s)
