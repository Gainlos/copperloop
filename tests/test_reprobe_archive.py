"""Offline replay and cross-assembly negative controls for the instrument swap."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.reprobe import archive, study, verification
from copperloop.reprobe import contract as c
from copperloop.revision import core
from copperloop.transferlab import originals

P = Path(__file__).resolve().parents[1] / "docs/evaluation/v64"
KEY = "CTL01-cc-3"


@pytest.fixture(scope="module")
def data():
    return core._read_record(P / "measurements.json")


@pytest.fixture(scope="module")
def context(data):
    prior = c.archive_data(P)
    return (
        prior,
        originals.references(P.parent),
        c.assignments(prior),
        study.roster(data["orders"], data["decisions"]),
    )


def test_archived_hypotheses():
    r = archive.load(P)
    t = r["totals"]
    assert t["identical"] and t["complete"]
    assert [
        t[k]
        for k in (
            "boards",
            "jobs",
            "families",
            "starts",
            "decisions",
            "assemblies",
            "flights",
            "transients",
        )
    ] == [3, 4, 2, 20, 120, 8, 36, 72]
    assert t["max_difference"] < 2e-6 and t["trials"] == 23552
    assert [t["arms"][k]["passed"] for k in c.ARMS] == [4, 8, 8, 16, 16, 16]
    fixed, guarded, joint = [t["arms"][k] for k in c.ARMS[-3:]]
    assert (fixed["failed"], fixed["optimal"], fixed["healthy_kept"], fixed["parts"]) == (
        4,
        8,
        0,
        24,
    )
    assert guarded | dict(work=0) == joint | dict(work=0)
    assert guarded["parts"] == 12 and guarded["correct_review"] == 4 and guarded["optimal"] == 16
    assert guarded["work"] == 33312 and joint["work"] == 155028
    for k, rows in r["rows"].items():
        assert rows["guarded"] | dict(work=0) == rows["joint"] | dict(work=0)
        assert rows["joint"]["action"] == r["bounds"]["tasks"][k]["action"]
    assert r["bounds"]["tables"]["cc"]["fixed_best"] == 4
    assert r["bounds"]["tables"]["pull"]["fixed_best"] == 4


def test_incomplete_batch_distinct(data):
    d = deepcopy(data)
    d["decisions"].pop(KEY + "-timing")
    with pytest.raises(ValueError, match="unconfirmed_repeat"):
        archive.compare(P, data, d)


@pytest.mark.parametrize(
    "field", ["work", "privilege", "sent", "spurious", "review", "uid", "clock"]
)
def test_guest_record_immutability(data, field):
    key = next(iter(data["orders"]))
    orders = {key: data["orders"][key]}
    decisions = {key + "-" + arm: deepcopy(data["decisions"][key + "-" + arm]) for arm in c.ARMS}
    first = decisions[key + "-keep"]
    if field == "work":
        first["submission"]["work"]["used"] = 0
    elif field == "privilege":
        first["environment"]["package"] = True
    elif field == "sent":
        first["trace"]["sent"].append(2)
    elif field == "spurious":
        first["packets"] = [2, 3]
    elif field == "review":
        first["submission"]["status"] = "review"
    elif field == "uid":
        first["environment"]["uid"] = 0
    else:
        first["submission"]["schedule"]["wait_ns"] = 0
    with pytest.raises(ValueError):
        verification.choices(orders, decisions)


@pytest.mark.parametrize(
    "attack",
    [
        "receipt",
        "missing",
        "board",
        "swap",
        "forged",
        "bill",
        "role",
        "geometry",
        "circuit",
        "runtime",
        "policy",
        "extra",
        "clock",
        "endpoint",
        "prediction",
        "spice",
        "scope",
        "ref",
    ],
)
def test_recompute_measurements(data, context, attack):
    builds = deepcopy(data["assemblies"])
    name = next(n for n, v in builds.items() if v["change"]["scope"]["changes"])
    build = builds[name]
    measurement = build["measurement"]
    board = measurement["board"]
    scope = build["change"]["scope"]
    load = next(iter(measurement["loads"].values()))
    source = board["receipt"]["job"]
    if attack == "receipt":
        board["receipt"]["submitted"] = "0" * 64
    elif attack == "missing":
        measurement["loads"].popitem()
    elif attack == "board":
        board["physical"]["after"]["saved"] = context[0]["cases"][source + "/participant"][
            "physical"
        ]["after"]["saved"]
    elif attack == "swap":
        x, y = list(measurement["loads"])[:2]
        measurement["loads"][x] = measurement["loads"][y]
    elif attack == "forged":
        board["status"] = "physical_failure"
    elif attack == "bill":
        build["change"]["receipt"]["bom"] = "0" * 64
    elif attack == "role":
        board["physical"]["channels"].reverse()
    elif attack == "geometry":
        board["physical"]["after"]["structure"]["linked"] += 1
    elif attack == "circuit":
        board["physical"]["after"]["structure"]["circuit_sha256"] = "0" * 64
    elif attack == "runtime":
        measurement["issue"] = "timeout"
    elif attack == "policy":
        board["analysis"]["status"] = "failed"
    elif attack == "extra":
        measurement["extra"] = True
    elif attack == "clock":
        load["fixture"]["schedule"]["wait_ns"] += 1
    elif attack == "endpoint":
        load["analysis"]["witnesses"]["error"]["pre"] ^= 1
    elif attack == "prediction":
        load["analysis"]["max_error"] = 0
    elif attack == "spice":
        load["check"]["measurements"][0]["absolute_error"][0][0] += 1
    elif attack == "scope":
        scope["files"].pop()
    else:
        scope["changes"][0]["ref"] = "R42"
    with pytest.raises(ValueError):
        verification.measurements(*context, builds)


@pytest.mark.parametrize("mode", ["runtime_error", "budget_exhausted"])
def test_incomplete_evidence_cannot_become_human_review(mode):
    trial = (
        {"issue": "lost_frame"}
        if mode == "runtime_error"
        else dict(submission=dict(status="budget", work=dict(used=0)))
    )
    row = archive.row({}, {}, trial, {}, {})
    assert row["issue"] == mode and row["status"] == "unresolved"
    totals = archive.aggregate({"x": {"keep": row}}, {}, "keep")
    assert (
        totals["unresolved"] == 1 and totals["passed"] == totals["failed"] == totals["review"] == 0
    )


def test_first_partial_batch_is_retained():
    incident = core._read_record(P / "incident.json")
    assert len(incident["events"]) == 56 and incident["uncollected"] == 64
    assert sum("issue" in t for t in incident["events"].values()) == 18
    assert incident["native"] == 0
