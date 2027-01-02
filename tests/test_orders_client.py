"""Synthetic client-side checks. Real process drills live in the host suite."""

import sys
from contextlib import asynccontextmanager
from itertools import product
from pathlib import Path

import pytest

from copperloop.orders import client


def test_command_binds_one_local_database_without_shell():
    target = Path("my folder") / "order.db"
    params = client._server(target)
    assert params.command == sys.executable
    assert params.args == ["-m", "copperloop", "orders", "serve", str(target)]


def test_any_subset_of_recorded_facts_and_parts_queries_only_whats_missing():
    for scope, station, permit in product(("single", "both"), ("left", "eco"), ("allow", "deny")):
        answers = dict(scope=scope, station=station, permit=permit)
        if scope == "single":
            questions, targets, action = ["scope", "station"], [station], station
        else:
            questions = ["scope", "permit"]
            targets, action = (
                (["common", "left", "eco"], "split")
                if permit == "allow"
                else (["common"], "review")
            )
        for flags in product((False, True), repeat=6):
            receipts = {
                k: dict(revision=1, answer=answers[k])
                for k, seen in zip(answers, flags[:3], strict=True)
                if seen
            }
            parts = {
                k: dict(status="review" if k == "common" else "proposed")
                for k, seen in zip(("common", "left", "eco"), flags[3:], strict=True)
                if seen
            }
            state = dict(receipts=receipts, parts=parts)
            pending = [(k, {}) for k in questions if k not in receipts]
            pending += [("select_parts", {"target": k}) for k in targets if k not in parts]
            pending += [("submit", {"action": action})]
            assert client._next(state) == pending[0]


def test_conflicts_stop_after_ten_writes(monkeypatch):
    writes = []

    @asynccontextmanager
    async def session(db):
        yield object()

    async def call(conn, name, args):
        if name == "resume":
            return dict(cursor="f" * 32, phase="open", epoch=1, receipts={}, parts={}, spent=0)
        if name == "brief":
            return {}
        writes.append(name)
        return {"status": "conflict"}

    monkeypatch.setattr(client, "_session", session)
    monkeypatch.setattr(client, "_call", call)
    with pytest.raises(ValueError, match="operation_limit"):
        client.propose(Path("unused"))
    assert writes == ["scope"] * 10


def test_unexpected_positive_common_does_not_fabricate_a_conflict():
    state = dict(
        receipts={
            "scope": {"revision": 1, "answer": "both"},
            "permit": {"revision": 1, "answer": "deny"},
        },
        parts={"common": {"status": "proposed"}},
    )
    with pytest.raises(ValueError, match="selection_evidence"):
        client._next(state)


def test_amendment_keeps_receipts_and_uses_distinct_request_ids(monkeypatch):
    writes = []
    state = dict(
        cursor="a" * 32,
        phase="open",
        epoch=1,
        spent=2,
        receipts={
            "scope": {"revision": 1, "answer": "single"},
            "station": {"revision": 1, "answer": "left"},
        },
        parts={"left": {"status": "proposed"}},
    )

    @asynccontextmanager
    async def session(db):
        yield object()

    async def call(conn, name, args):
        if name == "resume":
            return state.copy()
        if name == "brief":
            return {}
        writes.append((name, args))
        assert args["cursor"] == state["cursor"]
        state["cursor"] = format(int(state["cursor"], 16) + 1, "032x")
        if name == "station":
            state["receipts"]["station"] = {"revision": 2, "answer": "eco"}
            state["spent"] += 1
        elif name == "select_parts":
            assert args["target"] == "eco"
            state["parts"]["eco"] = {"status": "proposed"}
        elif name == "submit":
            state["phase"] = "draft"
        else:
            raise AssertionError(name)
        return dict(status="ok", cursor=state["cursor"])

    monkeypatch.setattr(client, "_session", session)
    monkeypatch.setattr(client, "_call", call)
    first = client.propose(Path("unused"))
    assert first["action"] == "left" and first["writes"] == 1
    state.update(cursor="b" * 32, phase="open", epoch=2)
    del state["receipts"]["station"]
    second = client.propose(Path("unused"))
    assert second["action"] == "eco" and second["writes"] == 3
    assert [n for n, _ in writes] == ["submit", "station", "select_parts", "submit"]
    assert len({args["request"] for _, args in writes}) == len(writes)
