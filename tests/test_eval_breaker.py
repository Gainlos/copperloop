"""Offline unit tests for the evaluation circuit breaker."""

import pytest

from copperloop.evaluation.breaker import (
    REASON_AUTH,
    REASON_CLUSTER,
    REASON_CONSECUTIVE_MODEL,
    REASON_HTTP,
    REASON_MALFORMED_TRANSPORT,
    REASONS,
    Breaker,
)


def make_row(
    *,
    model="deepseek-flash",
    status="passed",
    runtime=None,
    attempts=None,
    events=None,
    arm="agent",
    provider="rededa",
):
    if attempts is None:
        attempts = [{"passed": True, "outcome": "passed"}] if status == "passed" else []
    if events is None:
        events = []
    return {
        "arm": arm,
        "provider": provider,
        "model": model,
        "status": status,
        "runtime": runtime,
        "attempts": attempts,
        "events": events,
    }


def rejected_attempt():
    return {"passed": False, "outcome": "projection"}


def test_initial_reason_is_none():
    b = Breaker()
    assert b.reason is None


def test_ignores_local_controls():
    b = Breaker()
    local_rows = [
        make_row(
            arm="naive",
            provider="local",
            model="naive",
            status="runtime_error",
            runtime="RedEDA request failed with HTTP 500",
            attempts=[],
        ),
        make_row(
            arm="solver",
            provider="local",
            model="solver",
            status="budget_exhausted",
            attempts=[],
        ),
        {
            "model": "naive",
            "status": "budget_exhausted",
            "runtime": None,
            "attempts": [],
            "events": [],
        },
        {
            "api_protocol": "local",
            "model": "x",
            "status": "runtime_error",
            "runtime": "HTTP 401",
            "attempts": [],
            "events": [],
        },
    ]
    for row in local_rows:
        assert b.observe(row) is None
        assert b.reason is None


@pytest.mark.parametrize(
    ("runtime", "expected"),
    [
        ("RedEDA request failed with HTTP 400", REASON_HTTP),
        ("RedEDA request failed with HTTP 404", REASON_HTTP),
        ("RedEDA request failed with HTTP 429", REASON_HTTP),
        ("RedEDA request failed with HTTP 500", REASON_HTTP),
        ("RedEDA request failed with HTTP 503", REASON_HTTP),
        ("RedEDA request failed with HTTP 401", REASON_AUTH),
        ("RedEDA request failed with HTTP 403", REASON_AUTH),
        ("RedEDA API key is not configured", REASON_AUTH),
        ("RedEDA returned invalid JSON (HTTP 200)", REASON_MALFORMED_TRANSPORT),
        ("RedEDA returned unexpected payload (HTTP 200)", REASON_MALFORMED_TRANSPORT),
        ("RedEDA response missing content blocks (HTTP 200)", REASON_MALFORMED_TRANSPORT),
        ("RedEDA response contains invalid content block (HTTP 200)", REASON_MALFORMED_TRANSPORT),
        ("RedEDA response contains invalid text block (HTTP 200)", REASON_MALFORMED_TRANSPORT),
        ("RedEDA response missing usage metadata (HTTP 200)", REASON_MALFORMED_TRANSPORT),
        ("RedEDA response missing valid token counts (HTTP 200)", REASON_MALFORMED_TRANSPORT),
    ],
)
def test_hard_stop_is_immediate_and_sticky(runtime, expected):
    b = Breaker()
    row = make_row(status="runtime_error", runtime=runtime, attempts=[rejected_attempt()])
    reason = b.observe(row)
    assert reason == expected
    assert b.reason == expected
    assert reason in REASONS

    # Sticky across subsequent passing rows and local controls.
    assert b.observe(make_row(model="qwen4-max", status="passed")) == expected
    assert (
        b.observe(make_row(arm="naive", provider="local", model="naive", status="passed"))
        == expected
    )
    assert b.reason == expected


def test_http_200_missing_text_is_generic_not_hard():
    b = Breaker()
    r1 = make_row(
        model="deepseek-flash",
        status="runtime_error",
        runtime="RedEDA response missing text content (HTTP 200)",
        attempts=[],
    )
    assert b.observe(r1) is None
    assert b.reason is None

    # A second consecutive one for the same model trips consecutive failure, not malformed transport.
    r2 = make_row(
        model="deepseek-flash",
        status="runtime_error",
        runtime="RedEDA response missing text content (HTTP 200)",
        attempts=[],
    )
    assert b.observe(r2) == REASON_CONSECUTIVE_MODEL
    assert b.reason == REASON_CONSECUTIVE_MODEL


def test_two_consecutive_generic_failures_per_model_even_when_interleaved():
    b = Breaker()
    assert (
        b.observe(make_row(model="m1", status="runtime_error", runtime="TimeoutError", attempts=[]))
        is None
    )
    assert b.observe(make_row(model="m2", status="passed")) is None
    assert (
        b.observe(make_row(arm="naive", provider="local", model="naive", status="passed")) is None
    )
    assert (
        b.observe(make_row(model="m1", status="budget_exhausted", attempts=[]))
        == REASON_CONSECUTIVE_MODEL
    )
    assert b.reason == REASON_CONSECUTIVE_MODEL


def test_valid_submitted_task_failure_resets_model_streak():
    b = Breaker()
    assert (
        b.observe(
            make_row(
                model="m1", status="runtime_error", runtime="RedEDA request timed out", attempts=[]
            )
        )
        is None
    )
    assert (
        b.observe(
            make_row(
                model="m1",
                status="budget_exhausted",
                attempts=[rejected_attempt()],
                events=[
                    {
                        "tool": "submit",
                        "args": {"waypoints": []},
                        "reply": {"outcome": "projection"},
                    }
                ],
            )
        )
        is None
    )
    assert b.observe(make_row(model="m1", status="budget_exhausted", attempts=[])) is None
    assert b.reason is None


def test_cluster_4_of_5_across_models():
    b = Breaker()
    assert (
        b.observe(make_row(model="m1", status="runtime_error", runtime="TimeoutError", attempts=[]))
        is None
    )
    assert b.observe(make_row(model="m2", status="budget_exhausted", attempts=[])) is None
    assert (
        b.observe(make_row(model="m3", status="budget_exhausted", attempts=[rejected_attempt()]))
        is None
    )
    assert (
        b.observe(
            make_row(
                model="m4",
                status="runtime_error",
                runtime="RedEDA response missing text content (HTTP 200)",
                attempts=[],
            )
        )
        is None
    )
    assert b.observe(make_row(model="m5", status="budget_exhausted", attempts=[])) == REASON_CLUSTER
    assert b.reason == REASON_CLUSTER


def test_cluster_slides_over_last_5_and_ignores_local_controls():
    b = Breaker()
    assert (
        b.observe(make_row(model="m1", status="runtime_error", runtime="TimeoutError", attempts=[]))
        is None
    )
    assert b.observe(make_row(model="m2", status="passed")) is None
    assert b.observe(make_row(model="m3", status="passed")) is None
    assert b.observe(make_row(model="m4", status="budget_exhausted", attempts=[])) is None
    assert (
        b.observe(
            make_row(
                model="m5",
                status="runtime_error",
                runtime="RedEDA request failed due to transport error",
                attempts=[],
            )
        )
        is None
    )
    # Local controls must not push failures out of the 5-row live window.
    for _ in range(5):
        assert (
            b.observe(make_row(arm="solver", provider="local", model="solver", status="passed"))
            is None
        )
    assert b.observe(make_row(model="m1", status="passed")) is None
    # Window is now [m3:ok, m4:bad, m5:bad, m1:ok] -> 2/4, still fine.
    assert b.reason is None


def test_reasons_are_safe_fixed_labels_only():
    b = Breaker()
    secret = "sk-live-SUPERSECRET-TOKEN-12345"
    reason = b.observe(
        make_row(
            model="m1",
            status="runtime_error",
            runtime=f"RedEDA request failed with HTTP 500 ({secret})",
            attempts=[],
        )
    )
    assert reason in REASONS
    assert secret not in reason


def test_minimal_row_shape_and_sliding_cluster_trigger():
    b = Breaker()
    rows = [
        {
            "model": "m1",
            "status": "passed",
            "runtime": None,
            "attempts": [{"passed": True}],
            "events": [],
        },
        {
            "model": "m2",
            "status": "runtime_error",
            "runtime": "TimeoutError",
            "attempts": [],
            "events": [],
        },
        {
            "model": "m3",
            "status": "budget_exhausted",
            "runtime": None,
            "attempts": [],
            "events": [],
        },
        {
            "model": "m4",
            "status": "runtime_error",
            "runtime": "RuntimeError",
            "attempts": [rejected_attempt()],
            "events": [],
        },
        {
            "model": "m5",
            "status": "passed",
            "runtime": None,
            "attempts": [{"passed": True}],
            "events": [],
        },
    ]
    for row in rows:
        assert b.observe(row) is None
    # Next failure pushes m1:passed out of the 5-row window -> 4 of last 5 are runtime/empty.
    assert (
        b.observe(
            {
                "model": "m1",
                "status": "budget_exhausted",
                "runtime": None,
                "attempts": [],
                "events": [],
            }
        )
        == REASON_CLUSTER
    )
    assert b.reason == REASON_CLUSTER
