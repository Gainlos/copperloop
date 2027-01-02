import pytest

from copperloop.budget_study.stats import summarize

CAPS = (20000, 40000, 80000)
REPEATS = (1, 2, 3)


def _row(
    arm="m",
    product="p",
    repeat=1,
    cap=20000,
    status="pass",
    participant="delivered",
    reason=None,
    events=None,
    elapsed_s=1.0,
    previews=0,
):
    return {
        "arm": arm,
        "product": product,
        "repeat": repeat,
        "cap": cap,
        "status": status,
        "participant": participant,
        "reason": reason,
        "events": [] if events is None else events,
        "elapsed_s": elapsed_s,
        "previews": previews,
    }


def _full(arm="m", product="p"):
    return [
        _row(arm=arm, product=product, cap=cap, repeat=repeat) for cap in CAPS for repeat in REPEATS
    ]


def _slot(rows, cap, repeat):
    return next(row for row in rows if row["cap"] == cap and row["repeat"] == repeat)


def test_group_and_total_metrics_with_unrun():
    rows = _full()

    _slot(rows, 20000, 1).update(
        status="pass",
        participant="delivered",
        elapsed_s=10.0,
        previews=1,
        events=[{"tokens": [10, 5]}, {"tokens": None}],
    )
    _slot(rows, 20000, 2).update(
        status="runtime_error",
        participant="other",
        elapsed_s=20.0,
        previews=2,
        events=[{"tokens": None}, {"tokens": None}],
    )
    _slot(rows, 20000, 3).update(
        status="unrun",
        participant="not_run",
        elapsed_s=999.0,
        previews=0,
        events=[],
    )
    _slot(rows, 40000, 1).update(
        status="pass",
        participant="delivered",
        elapsed_s=1.0,
        previews=4,
        events=[{"tokens": [2, 3]}, {"tokens": [4, 6]}],
    )
    _slot(rows, 40000, 2).update(
        status="budget_exhausted",
        participant="other",
        elapsed_s=2.0,
        previews=5,
        events=[{"tokens": None}],
    )
    _slot(rows, 40000, 3).update(
        status="invalid_submission",
        participant="delivered",
        elapsed_s=30.0,
        previews=6,
        events=[{"tokens": [1, 1]}],
    )
    for repeat, elapsed, previews in ((1, 4.0, 7), (2, 6.0, 8), (3, 100.0, 9)):
        _slot(rows, 80000, repeat).update(
            status="pass",
            participant="delivered",
            elapsed_s=elapsed,
            previews=previews,
            events=[],
        )

    out = summarize(rows)

    assert out["groups"] == [
        {
            "arm": "m",
            "product": "p",
            "cap": 20000,
            "observed": 2,
            "passed": 1,
            "delivered": 1,
            "runtime_errors": 1,
            "budget_exhausted": 0,
            "invalid_submissions": 0,
            "unrun": 1,
            "reported_tokens": 15,
            "missing_requests": 3,
            "requests": 4,
            "median_s": 15.0,
            "previews": 3,
            "pass_at_1": None,
            "pass_at_3": None,
            "pass_all_3": None,
        },
        {
            "arm": "m",
            "product": "p",
            "cap": 40000,
            "observed": 3,
            "passed": 1,
            "delivered": 2,
            "runtime_errors": 0,
            "budget_exhausted": 1,
            "invalid_submissions": 1,
            "unrun": 0,
            "reported_tokens": 17,
            "missing_requests": 1,
            "requests": 4,
            "median_s": 2.0,
            "previews": 15,
            "pass_at_1": 1 / 3,
            "pass_at_3": 1,
            "pass_all_3": 0,
        },
        {
            "arm": "m",
            "product": "p",
            "cap": 80000,
            "observed": 3,
            "passed": 3,
            "delivered": 3,
            "runtime_errors": 0,
            "budget_exhausted": 0,
            "invalid_submissions": 0,
            "unrun": 0,
            "reported_tokens": None,
            "missing_requests": 0,
            "requests": 0,
            "median_s": 6.0,
            "previews": 24,
            "pass_at_1": 1.0,
            "pass_at_3": 1,
            "pass_all_3": 1,
        },
    ]
    assert out["totals"] == [
        {
            "cap": 20000,
            "observed": 2,
            "passed": 1,
            "delivered": 1,
            "runtime_errors": 1,
            "budget_exhausted": 0,
            "invalid_submissions": 0,
            "unrun": 1,
            "reported_tokens": 15,
            "missing_requests": 3,
            "requests": 4,
            "median_s": 15.0,
            "previews": 3,
        },
        {
            "cap": 40000,
            "observed": 3,
            "passed": 1,
            "delivered": 2,
            "runtime_errors": 0,
            "budget_exhausted": 1,
            "invalid_submissions": 1,
            "unrun": 0,
            "reported_tokens": 17,
            "missing_requests": 1,
            "requests": 4,
            "median_s": 2.0,
            "previews": 15,
        },
        {
            "cap": 80000,
            "observed": 3,
            "passed": 3,
            "delivered": 3,
            "runtime_errors": 0,
            "budget_exhausted": 0,
            "invalid_submissions": 0,
            "unrun": 0,
            "reported_tokens": None,
            "missing_requests": 0,
            "requests": 0,
            "median_s": 6.0,
            "previews": 24,
        },
    ]


def test_pairs_count_wins_losses_ties_and_delta_for_observed_repeats():
    rows = _full()
    _slot(rows, 20000, 1)["status"] = "physical_failure"
    _slot(rows, 20000, 2)["status"] = "electrical_failure"
    _slot(rows, 20000, 3)["status"] = "pass"
    _slot(rows, 40000, 1)["status"] = "pass"
    _slot(rows, 40000, 2)["status"] = "pass"
    _slot(rows, 40000, 3)["status"] = "runtime_error"
    _slot(rows, 80000, 1)["status"] = "pass"
    _slot(rows, 80000, 2)["status"] = "pass"
    _slot(rows, 80000, 3)["status"] = "unrun"

    out = summarize(rows)

    assert out["pairs"] == [
        {
            "arm": "m",
            "product": "p",
            "left": 20000,
            "right": 40000,
            "n": 3,
            "wins": 2,
            "losses": 1,
            "ties": 0,
            "delta": 1 / 3,
        },
        {
            "arm": "m",
            "product": "p",
            "left": 20000,
            "right": 80000,
            "n": 2,
            "wins": 2,
            "losses": 0,
            "ties": 0,
            "delta": None,
        },
        {
            "arm": "m",
            "product": "p",
            "left": 40000,
            "right": 80000,
            "n": 2,
            "wins": 0,
            "losses": 0,
            "ties": 2,
            "delta": None,
        },
    ]


def test_groups_totals_and_pairs_are_sorted():
    rows = _full(arm="b", product="q") + _full(arm="a", product="z") + _full(arm="a", product="y")

    out = summarize(rows)

    assert [(g["arm"], g["product"], g["cap"]) for g in out["groups"]] == [
        ("a", "y", 20000),
        ("a", "y", 40000),
        ("a", "y", 80000),
        ("a", "z", 20000),
        ("a", "z", 40000),
        ("a", "z", 80000),
        ("b", "q", 20000),
        ("b", "q", 40000),
        ("b", "q", 80000),
    ]
    assert [t["cap"] for t in out["totals"]] == [20000, 40000, 80000]
    assert [(p["arm"], p["product"], p["left"], p["right"]) for p in out["pairs"]] == [
        ("a", "y", 20000, 40000),
        ("a", "y", 20000, 80000),
        ("a", "y", 40000, 80000),
        ("a", "z", 20000, 40000),
        ("a", "z", 20000, 80000),
        ("a", "z", 40000, 80000),
        ("b", "q", 20000, 40000),
        ("b", "q", 20000, 80000),
        ("b", "q", 40000, 80000),
    ]


def test_rejects_partial_matrix():
    rows = _full()
    with pytest.raises(ValueError):
        summarize(rows[:-1])


def test_rejects_duplicate_slot():
    rows = _full()
    rows.append(dict(rows[0]))
    with pytest.raises(ValueError):
        summarize(rows)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda row: row.update(repeat=True),
        lambda row: row.update(previews=True),
        lambda row: row.update(events=[{"tokens": [True, 0]}]),
        lambda row: row.update(events=[{"tokens": [0, False]}]),
    ],
)
def test_rejects_bool_as_int(mutate):
    rows = _full()
    mutate(rows[0])
    with pytest.raises(ValueError):
        summarize(rows)


def test_rejects_unknown_status():
    rows = _full()
    rows[0]["status"] = "mystery"
    with pytest.raises(ValueError):
        summarize(rows)


@pytest.mark.parametrize(
    "field,value",
    [
        ("cap", 123),
        ("repeat", 0),
        ("repeat", 4),
    ],
)
def test_rejects_invalid_cap_or_repeat(field, value):
    rows = _full()
    rows[0][field] = value
    with pytest.raises(ValueError):
        summarize(rows)
