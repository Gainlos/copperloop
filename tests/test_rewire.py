"""Single-branch scope, paired threshold changes and proof-carrying refusal."""

from pathlib import Path

import pytest

from copperloop.rewire import archive, grade, order, permit, witness

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v78"


def test_dual_budget():
    regular = order.limits(order.ORDERS["P05"], 250)
    strict = order.limits(order.ORDERS["P06"], 250)
    assert regular["copper_na"] == 1_387_500 and strict["copper_na"] == 762_500
    assert order.limits(order.ORDERS["P06"], 25)["copper_na"] == 3_687_500
    assert sum(strict["fixed_na"].values()) + strict["copper_na"] == 5_000_000


def test_same_artifact_different_orders():
    study = archive.load(ROOT)
    d = study["data"]
    assert len(d["projects"]) == 7 and len(d["solutions"]) == 78
    expected = ["keep", "plus", "keep", "minus", "plus", "review"]
    assert [r["action"] for r in study["summary"]["orders"].values()] == expected
    a, b = d["entries"][2:4]
    assert a["start"]["sha"] == b["start"]["sha"]
    assert a["start"]["measurement"]["ok"] and not b["start"]["measurement"]["ok"]
    a, b = d["entries"][4:]
    assert a["after"]["sha"] == b["after"]["sha"]
    assert a["after"]["measurement"]["ok"] and not b["after"]["measurement"]["ok"]
    assert not a["start"]["measurement"]["review"] and b["start"]["measurement"]["review"]


@pytest.mark.parametrize(
    "mut",
    [
        "role",
        "stage",
        "order",
        "side",
        "solver",
        "ref",
        "cache",
        "extra",
        "drc",
        "spread",
        "missing",
        "gate",
    ],
)
def test_distrust(mut):
    d = archive.load(ROOT)["data"]
    record = d["entries"][0]
    project = d["projects"][record["start"]["sha"]]
    point = project["observations"][0]
    sol = d["solutions"][point["keys"]["GND"]]
    if mut == "role":
        record["start"]["delta"]["action"] = "edit"
    if mut == "stage":
        record["after"] = record["start"]
    if mut == "order":
        record["key"] = "P05"
    if mut == "side":
        record["after"]["delta"]["side"] = "minus"
    if mut == "solver":
        sol["mv"]["U2.5"] += 0.0001
    if mut == "ref":
        point["keys"]["SENSE"] = point["keys"]["GND"]
    if mut == "cache":
        d["solutions"]["unseen"] = sol
    if mut == "extra":
        d["projects"]["unseen"] = project
    if mut == "drc":
        project["native"]["unconnected"] = 1
    if mut == "spread":
        sol["kcl_na"] = 1100
    if mut == "missing":
        project["observations"].pop()
    if mut == "gate":
        record["start"]["measurement"]["ok"] = False
    with pytest.raises(ValueError):
        archive.report(d)


@pytest.mark.parametrize(
    "bad",
    ["loop", "oversize", "boolean", "nan", "wrong_pin", "angle", "under", "null", "out", "corner"],
)
def test_reject_paths(bad):
    p = witness.high()
    if bad == "loop":
        p.insert(1, p[2])
    if bad == "oversize":
        p = p * 7
    if bad == "boolean":
        p[1][0] = True
    if bad == "nan":
        p[1][0] = float("nan")
    if bad == "wrong_pin":
        p[0][1] += 1
    if bad == "angle":
        p[1][1] += 1
    if bad == "under":
        p = [order.coords(a) for a in order.ROUTES["plus"][0]]
    if bad == "null":
        p = []
    if bad == "out":
        p[2][1] = 810000
    if bad == "corner":
        p.insert(1, [1161600, p[0][1]])
    with pytest.raises(ValueError):
        permit.points(order.ORDERS["P02"], "plus", p)


def test_infeasibility_depends_on_both_legs():
    d = archive.load(ROOT)["data"]
    start = d["entries"][-1]["start"]
    raw = d["projects"][start["sha"]]
    proof = grade.budget(order.ORDERS["P06"], raw)
    assert proof["proof_na"] == min(t["used_na"] for t in proof["taps"].values())
    assert proof["proof_na"] > 762_500
    for which in ("plus", "minus"):
        i = proof["taps"][which]["witness"]
        field = "tap_high_mohm" if which == "plus" else "tap_low_mohm"
        assert raw["observations"][i]["values"][field] * 1.25 > 0.7625
