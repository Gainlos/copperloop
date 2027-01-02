"""Joint requirements must be checked on a single delivered decoder."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.chord import decoder
from copperloop.engineering.review import fingerprint
from copperloop.ensemble import archive, audit, dashboard, orders, planner

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v70"


@pytest.fixture(scope="module")
def replay():
    return archive.load(ROOT)


def test_single_group_can_hide_a_joint_collision():
    slots = list(range(9))
    parts = [1, 0, 0, 0, 1, 0, 0, 0, 0]
    groups = orders.pairs("M1")
    assert all(planner.standalone(slots, parts, orders.actions([p])) for p in groups)
    seen = audit.logical(slots, parts, orders.actions(groups))
    assert seen == dict(first=[0, 1, 4], second=[0, 3, 4], bits="001001111")


def test_preserving_wiring_can_succeed_on_other_orders():
    picked, _ = planner.stay([(0, 1), (1, 2)], False)
    assert picked and len(picked) == 1
    assert planner.standalone(*picked[0], orders.actions([(0, 1), (1, 2)]))


def test_charges_and_outcomes(replay):
    summary, bank = replay
    totals = summary["totals"]
    assert totals["distinct_routes"] == 69 and totals["native_panels"] == 21
    assert totals["products"] == 1 and totals["models"] == 0
    assert [totals["arms"][k]["quality"] for k in orders.ARMS] == [
        None,
        None,
        3561,
        3277,
        3204,
        3245,
    ]
    assert totals["comparisons"]["diverse-vs-shortlist"] == dict(
        paired=6, wins=0, ties=3, losses=3, difference=41
    )
    assert totals["comparisons"]["shortlist-vs-lower"]["wins"] == 5
    for k, row in summary["records"].items():
        for arm, out in row["outcomes"].items():
            if out["status"] == "delivered":
                files = archive.project(summary, bank, k, arm)
                assert (
                    fingerprint(files) == out["submission"]
                    and len(decoder.read(files[decoder.FILE])) == 512
                )
                assert (
                    out["measured"]["observations"] == row["actions"] * 2
                    and out["measured"]["min_margin_v"] > 0
                )
                assert out["quality"] >= row["bound"]
            else:
                with pytest.raises(ValueError, match="not_deliverable"):
                    archive.project(summary, bank, k, arm)
        if k in ("M7", "M8"):
            assert row["certificate"]["checked"] == 231840
        if k in ("M5", "M6"):
            assert row["exact"]["counts"] == [0, 0, 1728] and row["actions"] == 77
        if k in ("M1", "M2", "M3"):
            trial = row["outcomes"]["separate"]
            assert all(trial["separate"]) and trial["measured"]["status"] == "collision"
    page = dashboard.render(summary)
    assert page.count("<article>") == 48 and page.count("<section ") == 8 and "http" not in page


@pytest.mark.parametrize("change", ["via", "length", "lower", "score", "route", "layout"])
def test_routed_choices_cannot_be_repriced(replay, change):
    setup = replay[1]["setup"]
    key = next(iter(setup["routes"]))
    row = deepcopy(setup["routes"][key])
    if change == "via":
        row["vias"] += 1
    if change == "length":
        row["length"] -= 1
    if change == "lower":
        row["lower"] -= 1
    if change == "score":
        row["cost"] -= 1
    if change == "route":
        row["wires"]["tracks"].pop()
    if change == "layout":
        row["slots"].reverse()
    with pytest.raises(ValueError):
        audit.route(key, row)


@pytest.mark.parametrize(
    "groups", [[], [(0, 9)], [(3, 3)], [(0, True)], [(1, 2), (1, 2)], [(2, 1)], [[2]], "01", None]
)
def test_invalid_modifier_requests(groups):
    with pytest.raises(ValueError):
        orders.actions(groups)


def test_more_templates_are_not_automatically_better(replay):
    record = replay[0]["records"]["M6"]["outcomes"]
    assert record["shortlist"]["routes"] == record["diverse"]["routes"] == 6
    assert record["shortlist"]["quality"] < record["diverse"]["quality"]
