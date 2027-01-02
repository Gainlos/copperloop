import copy
from pathlib import Path

import pytest

from copperloop.blindprobe import audit, hub, instrument, participant, transfer
from copperloop.docking.contract import pin

ROOT = Path("docs/evaluation/v87")


@pytest.fixture(scope="module")
def frozen():
    return audit.load(ROOT)


def test_scores(frozen):
    summary, grades, record = frozen
    assert pin(transfer.identity()) == audit.CLIENT
    assert not summary["different"] and summary["arms"] == summary["reverse"]
    assert [summary["arms"][a]["minimal"] for a in instrument.ARMS] == [2, 2, 6, 6]
    assert [summary["arms"][a]["probes"] for a in instrument.ARMS] == [0, 160, 137, 136]
    assert len(record["native"]) == 6
    assert [len(batch) for batch in grades] == [48, 48]
    for result in grades:
        assert result["B02-walk"]["first"] == 16
        assert result["B02-linear"]["status"] == "deferred"
        assert result["B12-linear"]["first"] == 12
        assert result["B12-walk"]["status"] == "deferred"
        assert all(r["status"] == "deferred" for r in result.values() if not r["feasible"])
        assert all(r["minimal"] for r in result.values() if r["status"] == "selected")


def test_no_identity_in_payload(frozen):
    for s in frozen[2]["batches"][0]["sessions"].values():
        first = s["ledger"][0]["reply"]
        assert set(first) == {"counts", "start", "limit", "previews", "reserves"}
        assert "R30" not in str(s["ledger"])
        for probe in s["ledger"][1:-1]:
            assert probe["name"] == "probe" and set(probe["reply"]) == {"reserves"}


@pytest.mark.parametrize(
    "counts,origin,cap",
    [
        ([1], [0], 1),
        ([2, 4], [0, 1], 2),
        ([5, 2, 3], [2, 1, 2], 2),
        ([8] * 6, [4, 1, 7, 3, 3, 2], 2),
    ],
)
def test_range(counts, origin, cap):
    points = list(participant.space(counts, tuple(origin), cap))
    assert len(points) == len(set(points)) == instrument.size(counts, cap) - 1
    for arm in instrument.ARMS:
        meter = instrument.Meter(counts, origin, cap, lambda _: [-1])
        decision = participant.act(meter.ask, arm)
        assert decision == dict(deferred=True)
        assert len(meter.observations) == (1 if arm == "hold" else min(17, len(points) + 1))


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 1e16, True, None, "1"])
def test_number(value):
    meter = instrument.Meter([3], [1], 1, lambda _: [value])
    with pytest.raises(ValueError):
        meter.ask("open_order", {})


@pytest.mark.parametrize(
    "levels", [[0] * 7, [0] * 6, [4, 1, 7, 3, 3, 8], [4, 1, 7, 3, 3, 2.0], [4, True, 7, 3, 3, 2]]
)
def test_domain(levels):
    meter = hub.meter("B01")
    meter.ask("open_order", {})
    with pytest.raises(ValueError):
        meter.ask("probe", dict(levels=levels))


def test_no_duplicate_or_unseen_acceptance():
    m = instrument.Meter([20], [0], 1, lambda levels: [levels[0] - 5])
    m.ask("open_order", {})
    for op, x in (("probe", 0), ("accept", 0), ("accept", 15)):
        with pytest.raises(ValueError):
            m.ask(op, dict(levels=[x]))
    for i in range(1, 17):
        m.ask("probe", dict(levels=[i]))
    with pytest.raises(ValueError):
        m.ask("probe", dict(levels=[17]))
    assert m.ask("accept", dict(levels=[5])) == dict(levels=[5])
    with pytest.raises(ValueError):
        m.ask("defer", {})


def test_observation_shape_and_oversize():
    with pytest.raises(ValueError):
        instrument.Meter([256] * 3, [0] * 3, 3, lambda x: [0])
    m = instrument.Meter([2], [0], 1, lambda x: [0] * (1 + x[0]))
    m.ask("open_order", {})
    with pytest.raises(ValueError):
        m.ask("probe", dict(levels=[1]))


@pytest.mark.parametrize("field", ["sequence", "reply", "score", "wire", "isolation"])
def test_replay_corruption(frozen, field):
    s = copy.deepcopy(frozen[2]["batches"][0]["sessions"]["B05-linear"])
    if field == "sequence":
        s["ledger"].reverse()
    if field == "reply":
        s["ledger"][1]["reply"]["reserves"][0] = 42
    if field == "score":
        s["decision"] = dict(deferred=True)
    if field == "wire":
        s["transport"]["packets"][1] = 3
    if field == "isolation":
        s["transport"]["environment"]["project"] = True
    with pytest.raises(ValueError):
        transfer.replay(s, "linear", hub.meter("B05"))
