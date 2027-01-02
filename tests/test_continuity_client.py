"""Recovery tests use synthetic requests and replies, no project or external service."""

import json
from copy import deepcopy

import pytest

from copperloop.blind.workorder import canonical, digest
from copperloop.continuity.client import Client

SESSION = "01ab" * 16


def _receipt(request, sequence=1, **changes):
    body = dict(
        session=request["session"],
        op_id=request["op_id"],
        previous=request["previous"],
        request_sha256=digest(canonical(request)),
        sequence=sequence,
        response=dict(ok=True, revision=0, state="editing", remaining=32 - sequence, result={}),
    )
    body.update(changes)
    return dict(**body, head=digest(canonical(body)))


def _restart(client):
    snapshot = client.snapshot()
    return Client.restore(json.loads(canonical(snapshot)), digest(canonical(snapshot)))


def test_prepare_normalizes_once_and_preserves_the_pending_operation_across_restarts():
    client = Client(SESSION)
    assert client.head == client.session == SESSION
    assert client.attempts == client.sequence == 0
    assert client.pending is None
    assert _restart(client).snapshot() == client.snapshot()
    args = {"x": 1, "y": 3.25, "radius": 1}
    prepared = client.prepare("q", "window", args)
    assert prepared == dict(
        session=SESSION,
        previous=SESSION,
        op_id="q",
        tool="window",
        args=args | {"offset": 0, "limit": 32},
    )
    prepared["args"]["x"] = args["x"] = 999
    assert client.pending["args"]["x"] == 1
    with pytest.raises(ValueError, match="no_outstanding_send"):
        client.accept(_receipt(client.pending))
    sent = _restart(client)
    first = sent.send()
    assert sent.attempts == 1 and sent.sequence == 0
    original = canonical(first)
    first["args"]["x"] = 3
    with pytest.raises(ValueError, match="operation_pending"):
        sent.prepare("q", "window", args)
    with pytest.raises(ValueError, match="operation_pending"):
        sent.prepare("different", "draft", {})
    replay = _restart(sent)
    assert canonical(replay.send()) == original
    reply = _receipt(json.loads(original))
    assert replay.accept(reply) == reply["response"]
    assert replay.head == reply["head"] and replay.attempts == 2 and replay.sequence == 1
    assert replay.pending is None
    resumed = _restart(replay)
    assert resumed.prepare("next", "draft", {})["previous"] == replay.head
    assert resumed.attempts == 2
    assert resumed.send()["op_id"] == "next"
    assert resumed.attempts == 3


def test_invalid_preparation_does_not_claim_an_operation_or_consume_a_send():
    for session in ("a", "A" * 64, None, True):
        with pytest.raises(ValueError, match="invalid_session"):
            Client(session)
    client = Client(SESSION)
    with pytest.raises(ValueError, match="no_pending"):
        client.send()
    for op_id, tool, args in [
        ("x!", "draft", {}),
        ("x", "edit", {"revision": False, "values": {}}),
        ("x", "window", {"x": "0", "y": 1, "radius": 1}),
        ("x", "export", {}),
    ]:
        with pytest.raises(ValueError):
            client.prepare(op_id, tool, args)
    assert client.attempts == 0 and client.pending is None and client.head == SESSION
    client.prepare("x", "draft", {})
    client.accept(_receipt(client.send()))
    with pytest.raises(ValueError, match="op_id_reused"):
        _restart(client).prepare("x", "anchors", {})


def test_mismatched_receipts_even_with_recomputed_digests_are_rejected_atomically():
    client = Client(SESSION)
    client.prepare("mine", "edit", dict(revision=0, values={"R101": "1k"}))
    request = client.send()
    response = dict(
        ok=True, revision=1, remaining=31, state="editing", result={"nested": [True, 0, None]}
    )
    valid = _receipt(request, response=response)
    fake = deepcopy(request)
    fake["args"]["values"]["R101"] = "10k"
    before = client.snapshot()
    invalid = [
        None,
        {},
        {"error": False},
        valid | {"extra": 1},
        valid | {"head": "b" * 64},
        _receipt(request, session="a" * 64, response=response),
        _receipt(request, op_id="other", response=response),
        _receipt(request, previous="2" * 64, response=response),
        _receipt(fake, response=response),
        _receipt(request, sequence=True, response=response),
        _receipt(request, sequence=2, response=response),
        valid | {"response": response | {"result": {"changed": True}}},
        valid | {"response": response | {"result": {"bad": float("inf")}}},
        valid | {"response": response | {"result": {"bad": (1, 2)}}},
        *(
            _receipt(request, response=response | delta)
            for delta in [
                {"state": "submitted"},
                {"remaining": 30},
                {"remaining": 31.0},
                {"revision": True},
                {"revision": 0},
                {"ok": 1},
                {"result": None},
                {"error": "side_channel"},
            ]
        ),
    ]
    for reply in invalid:
        with pytest.raises(ValueError):
            client.accept(reply)
        assert client.snapshot() == before
    confirmation = client.accept(valid)
    assert confirmation == response
    confirmation["result"]["nested"].clear()
    assert valid["response"]["result"]["nested"]
    with pytest.raises(ValueError, match="no_outstanding_send"):
        client.accept(valid)
    client.prepare("later", "draft", {})
    client.send()
    with pytest.raises(ValueError):
        client.accept(valid)
    assert client.head == valid["head"] and client.sequence == 1


def test_only_business_rejections_are_committed_and_count_towards_the_session_limit():
    client = Client(SESSION)
    for seq in range(1, 33):
        client.prepare(f"a{seq}", "edit", dict(revision=2, values={"R101": "1k"}))
        request = client.send()
        denial = dict(
            ok=False, revision=0, remaining=32 - seq, state="editing", error="stale_revision"
        )
        if seq == 1:
            with pytest.raises(ValueError, match="receipt_stale_revision"):
                client.accept(_receipt(request))
            for code in ("budget_exhausted", "already_submitted", "private message"):
                with pytest.raises(ValueError, match="receipt_error"):
                    client.accept(_receipt(request, response=denial | {"error": code}))
        reply = _receipt(request, seq, response=denial)
        assert client.accept(reply) == denial
        assert client.sequence == seq and client.attempts == seq
        client = _restart(client)
    with pytest.raises(ValueError, match="session_closed"):
        client.prepare("overflow", "draft", {})


def test_third_send_is_final_but_a_late_confirmation_can_still_complete_submission():
    client = Client(SESSION)
    client.prepare("a", "submit", {"revision": 0})
    for count in range(1, 4):
        request = client.send()
        before = client.snapshot()
        with pytest.raises(ValueError, match="^protocol_rejected$"):
            client.accept({"error": "private-marker"})
        assert client.snapshot() == before
        client = _restart(client)
        assert client.attempts == count and client.pending == request
    with pytest.raises(ValueError, match="send_limit"):
        client.send()
    with pytest.raises(ValueError, match="operation_pending"):
        client.prepare("new", "draft", {})
    assert client.attempts == 3
    reply = _receipt(
        request, response=dict(ok=True, revision=0, remaining=31, state="submitted", result={})
    )
    client.accept(reply)
    assert client.head == reply["head"] and client.attempts == 3 and client.sequence == 1
    with pytest.raises(ValueError, match="session_closed"):
        _restart(client).prepare("more", "draft", {})


def test_snapshot_rejects_rollback_with_same_head_and_invalid_structural_invariants():
    client = Client(SESSION)
    client.prepare("a", "window", dict(x=0, y=1, radius=2))
    old = client.snapshot()
    client.send()
    current = client.snapshot()
    expected = digest(canonical(current))
    assert old["head"] == current["head"]
    with pytest.raises(ValueError, match="snapshot_mismatch"):
        Client.restore(old, expected)
    current["pending"]["args"]["x"] = 44
    assert client.pending["args"]["x"] == 0
    with pytest.raises(ValueError, match="snapshot_mismatch"):
        Client.restore(current, expected)
    extra = client.pending
    del extra["args"]["offset"]
    for mutation in [
        {"head": "a" * 64},
        {"confirmed": {"a": True}},
        {"sent": 4},
        {"sent": True},
        {"pending": None},
        {"pending": client.pending | {"session": "3" * 64}},
        {"pending": client.pending | {"previous": "4" * 64}},
        {"pending": extra},
        {"revision": 1},
        {"submitted": True},
        {"version": "other"},
        {"extra": False},
    ]:
        invalid = client.snapshot() | mutation
        with pytest.raises(ValueError):
            Client.restore(invalid, digest(canonical(invalid)))
