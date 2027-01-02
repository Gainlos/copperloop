"""Check the same MCP choices against the stored physical measurements."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.docking.contract import pin
from copperloop.lineage import gateway
from copperloop.wirelab import audit, study, workbench

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v79"


@pytest.fixture(scope="module")
def data():
    return audit.load(ROOT)


@pytest.fixture(scope="module")
def start():
    return audit.prior(ROOT)


def test_mechanisms(data):
    s = data["summary"]
    assert s["matched"]
    for batch in s["batches"]:
        arms = batch["arms"]
        assert [arms[k]["correct"] for k in study.ARMS] == [2, 4, 6, 6]
        assert arms["feedback"] == arms["meter"]
        assert arms["feedback"]["retried"] == 0
        assert batch["unique_projects"] == 7
        assert arms["feedback"]["delivered"] == 5


def test_no_cross_channel(data):
    for s in data["batches"][0]["sessions"].values():
        for turn in s["ledger"]:
            if turn["name"] not in ("brief", "copper"):
                continue
            raw = gateway.wire(turn["reply"])
            assert not any(
                key in raw for key in (s["key"].encode(), b"witness", b"score", b"proof.json")
            )
        assert set(s["transport"]["environment"]["modules"]) == set(study.bundle(s["arm"]))


def _replay(record, data, start):
    return audit.replay(
        record, start[record["key"]], data["previews"]["projects"], data["examiner"]["projects"]
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "commit",
        "index",
        "request",
        "ticket",
        "score",
        "length",
        "bends",
        "action",
        "isolation",
        "duplicate",
        "final",
        "attempts",
        "trace",
        "budget",
        "missing",
        "reply",
        "phase",
        "review",
        "issue",
    ],
)
def test_reject_forgery(data, start, mutation):
    batch = data["batches"][0]
    key = {"commit": "P06-keep", "review": "P06-meter", "index": "P06-feedback"}.get(
        mutation, "P02-feedback"
    )
    t = deepcopy(batch["sessions"][key])
    transport = t["transport"]
    turns = t["ledger"]
    end = turns[-1]
    if mutation in ("commit", "index"):
        fake = {"action": "review", "evidence": {"plus": 0, "minus": 0}}
        end["reply"] = fake
        t["decision"] = fake
        transport["queries"][-1].update(response=pin(fake), size=len(gateway.wire(fake)))
        transport["submission"] = fake
        transport["trace"]["received"][-1] = len(gateway.wire(dict(submission=fake)))
        t.pop("delivery", None)
        t["inspection"]["after"] = None
    if mutation == "request":
        turns[1]["args"] = {"side": "minus"}
    if mutation == "ticket":
        t["delivery"] = "0" * 64
    if mutation == "score":
        t["inspection"]["result"]["correct"] = False
    if mutation in ("length", "bends", "action"):
        d = t["inspection"]["after"]["delta"]
        patch = {"length": {"nm": 0}, "bends": {"bends": 0}, "action": {"action": "keep"}}[mutation]
        d.update(patch)
        t["inspection"]["result"].update({k: v for k, v in patch.items() if k != "action"})
    if mutation == "isolation":
        transport["environment"]["package"] = True
    if mutation == "duplicate":
        turns.extend(turns)
    if mutation == "final":
        transport["submission"] = {}
    if mutation == "attempts":
        transport["trace"]["attempts"] = 99
    if mutation == "trace":
        transport["trace"]["sent"] = []
    if mutation == "budget":
        turns[0]["reply"]["attempt_limit"] = 100
    if mutation == "missing":
        turns.pop()
    if mutation == "reply":
        turns[2]["reply"]["measurements"][0]["plus_na"] = 100
    if mutation == "phase":
        transport["trace"]["phase"] = "unknown"
    if mutation == "review":
        t["delivery"] = "bogus"
    if mutation == "issue":
        t["issue"] = transport["issue"] = "timeout"
        del t["inspection"]
    with pytest.raises(ValueError):
        _replay(t, batch, start)


def test_issued_tools():
    assert len(workbench.SCHEMAS) == 6
    for s in workbench.SCHEMAS.values():
        assert not s["additionalProperties"] and set(s["required"]) == s["properties"].keys()


def test_budget_state():
    desk = object.__new__(workbench.Workshop)
    desk.decision = None
    desk.ledger = []
    desk.started = True
    desk.used = 4
    desk.tickets = {"original": {}}
    with pytest.raises(ValueError, match="attempt_limit"):
        desk.ask("propose", dict(side="plus", path=[]))
    with pytest.raises(ValueError, match="unissued"):
        desk.ask("deliver", dict(ticket="other-session"))
    with pytest.raises(ValueError, match="index"):
        desk.ask("escalate", dict(plus=False, minus=0))
    assert desk.ask("deliver", dict(ticket="original"))["action"] == "deliver"
    with pytest.raises(ValueError, match="request"):
        desk.ask("brief", {})
