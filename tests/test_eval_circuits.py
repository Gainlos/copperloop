"""Offline unit tests for per-model evaluation circuit breakers."""

import json
from pathlib import Path

import pytest

from copperloop.evaluation.breaker import (
    REASON_AUTH,
    REASON_CONSECUTIVE_MODEL,
    REASON_HTTP,
    REASON_MALFORMED_TRANSPORT,
    REASONS,
)
from copperloop.evaluation.circuits import Circuits


def make_row(
    *,
    model="deepseek-flash",
    status="passed",
    runtime=None,
    attempts=None,
    submissions=None,
    arm="agent",
    provider="rededa",
):
    if attempts is None:
        attempts = [{"passed": True, "outcome": "passed"}] if status == "passed" else []
    row = {
        "arm": arm,
        "provider": provider,
        "model": model,
        "status": status,
        "runtime": runtime,
        "attempts": attempts,
        "events": [],
    }
    if submissions is not None:
        row["submissions"] = submissions
    return row


def rejected():
    return {"passed": False, "outcome": "projection"}


def test_initial_state_and_ignores_local_controls():
    c = Circuits()
    assert c.stopped == {}
    assert c.global_reason is None
    assert not c.blocked("deepseek-flash")

    for row in (
        make_row(
            arm="naive",
            provider="local",
            model="naive",
            status="runtime_error",
            runtime="RedEDA request failed with HTTP 401",
            attempts=[],
        ),
        make_row(
            arm="solver",
            provider="local",
            model="solver",
            status="runtime_error",
            runtime="RedEDA request failed with HTTP 429",
            attempts=[],
        ),
        {"api_protocol": "local", "model": "x", "status": "runtime_error", "runtime": "HTTP 500"},
    ):
        assert c.observe(row) is None
    assert c.stopped == {}
    assert c.global_reason is None


@pytest.mark.parametrize(
    ("runtime", "expected"),
    [
        ("RedEDA request failed with HTTP 400", REASON_HTTP),
        ("RedEDA request failed with HTTP 404", REASON_HTTP),
        ("RedEDA request failed with HTTP 500", REASON_HTTP),
        ("RedEDA request failed with HTTP 503", REASON_HTTP),
        ("RedEDA returned invalid JSON (HTTP 200)", REASON_MALFORMED_TRANSPORT),
    ],
)
def test_non_auth_http_and_malformed_halt_only_that_model(runtime, expected):
    c = Circuits()
    secret = "sk-live-SECRET-999"
    reason = c.observe(
        make_row(model="m1", status="runtime_error", runtime=f"{runtime} ({secret})", attempts=[])
    )
    assert reason == expected
    assert reason in REASONS and secret not in reason
    assert c.stopped == {"m1": expected}
    assert c.global_reason is None
    assert c.blocked("m1")
    assert not c.blocked("m2")
    assert c.observe(make_row(model="m2", status="passed")) is None
    assert c.observe(make_row(model="m1", status="passed")) is None


def test_interleaved_generic_failures_isolate_models_without_cluster_stop():
    c = Circuits()
    # Four distinct models fail once: no cross-model cluster stop.
    for m in ("m1", "m2", "m3", "m4"):
        assert c.observe(make_row(model=m, status="runtime_error", runtime="TimeoutError")) is None
    assert c.stopped == {}
    assert c.global_reason is None

    # Interleaved passing row on m2, then second consecutive failure on m1.
    assert c.observe(make_row(model="m2", status="passed")) is None
    assert (
        c.observe(make_row(model="m1", status="budget_exhausted", attempts=[]))
        == REASON_CONSECUTIVE_MODEL
    )
    assert c.stopped == {"m1": REASON_CONSECUTIVE_MODEL}
    assert c.global_reason is None
    assert c.blocked("m1")
    for m in ("m2", "m3", "m4", "m5"):
        assert not c.blocked(m)


def test_normal_failing_submission_resets_model_streak():
    c = Circuits()
    assert c.observe(make_row(model="m1", status="runtime_error", runtime="TimeoutError")) is None
    assert c.observe(make_row(model="m1", status="budget_exhausted", attempts=[rejected()])) is None
    assert c.observe(make_row(model="m1", status="budget_exhausted", attempts=[])) is None
    assert (
        c.observe(make_row(model="m1", status="budget_exhausted", attempts=[], submissions=1))
        is None
    )
    assert c.observe(make_row(model="m1", status="runtime_error", runtime="TimeoutError")) is None
    assert c.stopped == {}
    assert not c.blocked("m1")


@pytest.mark.parametrize(
    ("runtime", "expected"),
    [
        ("RedEDA request failed with HTTP 401", REASON_AUTH),
        ("RedEDA request failed with HTTP 403", REASON_AUTH),
        ("RedEDA API key is not configured", REASON_AUTH),
        ("RedEDA request failed with HTTP 429", REASON_HTTP),
    ],
)
def test_global_stop_on_auth_and_rate_limit_allows_inflight_finish(runtime, expected):
    c = Circuits()
    secret = "Bearer-TOPSECRET"
    reason = c.observe(
        make_row(model="m1", status="runtime_error", runtime=f"{runtime} {secret}", attempts=[])
    )
    assert reason == expected
    assert reason in REASONS and secret not in reason
    assert c.global_reason == expected
    assert c.stopped == {"m1": expected}
    assert c.blocked("m1")
    assert c.blocked("m2")
    assert c.blocked("unseen")

    # Already-started sessions on other models can finish without falsely tripping.
    assert c.observe(make_row(model="m2", status="passed")) is None
    assert c.stopped == {"m1": expected}
    assert c.global_reason == expected

    # An in-flight failure on another model still records its own stop without overwriting global.
    assert (
        c.observe(make_row(model="m3", status="runtime_error", runtime="HTTP 500")) == REASON_HTTP
    )
    assert c.stopped == {"m1": expected, "m3": REASON_HTTP}
    assert c.global_reason == expected


def test_evidence_replay_core4_interrupted_isolates_deepseek():
    batch = json.loads(Path("docs/evaluation/core4/interrupted.json").read_bytes())
    rows = batch["rows"]
    c = Circuits()
    reasons = [c.observe(row) for row in rows]
    assert reasons[:-1] == [None] * (len(rows) - 1)
    assert reasons[-1] == REASON_CONSECUTIVE_MODEL
    assert c.stopped == {"deepseek-flash": REASON_CONSECUTIVE_MODEL}
    assert c.global_reason is None
    assert c.blocked("deepseek-flash")
    for other in ("qwen4-max", "glm-5.4", "MiniMax/MiniMax-M4"):
        assert not c.blocked(other)
