import pytest

from copperloop.blind_study.stats import summarize


def row(
    arm="a",
    product="p",
    repeat=1,
    status="pass",
    elapsed_s=1.0,
    input_tokens=10,
    output_tokens=5,
    previews=2,
    **extra,
):
    return {
        "arm": arm,
        "product": product,
        "repeat": repeat,
        "status": status,
        "elapsed_s": elapsed_s,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "previews": previews,
        **extra,
    }


def test_empty_input_returns_empty_list():
    assert summarize([]) == []


def test_shuffled_rows_are_sorted_and_ordered_by_repeat():
    rows = [
        row(
            arm="b",
            product="z",
            repeat=3,
            status="pass",
            elapsed_s=2.0,
            input_tokens=0,
            output_tokens=30,
            previews=4,
        ),
        row(
            arm="a",
            product="p",
            repeat=2,
            status="physical_failure",
            elapsed_s=2.0,
            input_tokens=4,
            output_tokens=None,
            previews=None,
        ),
        row(
            arm="b",
            product="z",
            repeat=1,
            status="pass",
            elapsed_s=3.0,
            input_tokens=10,
            output_tokens=5,
            previews=2,
            note="ignored",
        ),
        row(
            arm="a",
            product="p",
            repeat=3,
            status="pass",
            elapsed_s=6.0,
            input_tokens=None,
            output_tokens=9,
            previews=3,
        ),
        row(
            arm="b",
            product="z",
            repeat=2,
            status="pass",
            elapsed_s=1.0,
            input_tokens=20,
            output_tokens=0,
            previews=0,
        ),
        row(
            arm="a",
            product="p",
            repeat=1,
            status="electrical_failure",
            elapsed_s=4.0,
            input_tokens=6,
            output_tokens=4,
            previews=1,
        ),
    ]
    assert summarize(rows) == [
        {
            "arm": "a",
            "product": "p",
            "statuses": ["electrical_failure", "physical_failure", "pass"],
            "observed": 3,
            "unrun": 0,
            "passed": 1,
            "failed_tasks": 2,
            "runtime_errors": 0,
            "budget_exhausted": 0,
            "pass_at_1": 1 / 3,
            "pass_at_3": 1,
            "pass_all_3": 0,
            "reported_tokens": 10,
            "reported_sessions": 1,
            "median_s": 4.0,
            "previews": 4,
        },
        {
            "arm": "b",
            "product": "z",
            "statuses": ["pass", "pass", "pass"],
            "observed": 3,
            "unrun": 0,
            "passed": 3,
            "failed_tasks": 0,
            "runtime_errors": 0,
            "budget_exhausted": 0,
            "pass_at_1": 1.0,
            "pass_at_3": 1,
            "pass_all_3": 1,
            "reported_tokens": 65,
            "reported_sessions": 3,
            "median_s": 2.0,
            "previews": 6,
        },
    ]


def test_unrun_masks_pass_rates_and_is_excluded_from_metrics():
    rows = [
        row(
            repeat=3,
            status="unrun",
            elapsed_s=999.0,
            input_tokens=1000,
            output_tokens=1000,
            previews=1000,
        ),
        row(repeat=1, status="pass", elapsed_s=1.0, input_tokens=10, output_tokens=5, previews=2),
        row(
            repeat=2,
            status="runtime_error",
            elapsed_s=None,
            input_tokens=7,
            output_tokens=None,
            previews=None,
        ),
    ]
    assert summarize(rows) == [
        {
            "arm": "a",
            "product": "p",
            "statuses": ["pass", "runtime_error", "unrun"],
            "observed": 2,
            "unrun": 1,
            "passed": 1,
            "failed_tasks": 1,
            "runtime_errors": 1,
            "budget_exhausted": 0,
            "pass_at_1": None,
            "pass_at_3": None,
            "pass_all_3": None,
            "reported_tokens": 15,
            "reported_sessions": 1,
            "median_s": 1.0,
            "previews": 2,
        },
    ]


def test_all_unrun_group_returns_null_rates_and_metrics():
    rows = [
        row(repeat=i, status="unrun", elapsed_s=0.0, input_tokens=0, output_tokens=0, previews=0)
        for i in (1, 2, 3)
    ]
    assert summarize(rows) == [
        {
            "arm": "a",
            "product": "p",
            "statuses": ["unrun", "unrun", "unrun"],
            "observed": 0,
            "unrun": 3,
            "passed": 0,
            "failed_tasks": 0,
            "runtime_errors": 0,
            "budget_exhausted": 0,
            "pass_at_1": None,
            "pass_at_3": None,
            "pass_all_3": None,
            "reported_tokens": None,
            "reported_sessions": 0,
            "median_s": None,
            "previews": None,
        },
    ]


def test_nulls_zero_and_mixed_errors_and_budgets():
    rows = [
        row(repeat=1, status="pass", elapsed_s=0.0, input_tokens=0, output_tokens=0, previews=0),
        row(
            repeat=2,
            status="runtime_error",
            elapsed_s=None,
            input_tokens=5,
            output_tokens=None,
            previews=None,
        ),
        row(
            repeat=3,
            status="budget_exhausted",
            elapsed_s=5.0,
            input_tokens=None,
            output_tokens=7,
            previews=None,
        ),
    ]
    assert summarize(rows) == [
        {
            "arm": "a",
            "product": "p",
            "statuses": ["pass", "runtime_error", "budget_exhausted"],
            "observed": 3,
            "unrun": 0,
            "passed": 1,
            "failed_tasks": 2,
            "runtime_errors": 1,
            "budget_exhausted": 1,
            "pass_at_1": 1 / 3,
            "pass_at_3": 1,
            "pass_all_3": 0,
            "reported_tokens": 0,
            "reported_sessions": 1,
            "median_s": 2.5,
            "previews": 0,
        },
    ]


def test_no_available_measurements_returns_null_and_zero_pass():
    rows = [
        row(
            repeat=1,
            status="invalid_artifact",
            elapsed_s=None,
            input_tokens=3,
            output_tokens=None,
            previews=None,
        ),
        row(
            repeat=2,
            status="runtime_error",
            elapsed_s=None,
            input_tokens=None,
            output_tokens=4,
            previews=None,
        ),
        row(
            repeat=3,
            status="procurement_failure",
            elapsed_s=None,
            input_tokens=None,
            output_tokens=None,
            previews=None,
        ),
    ]
    assert summarize(rows) == [
        {
            "arm": "a",
            "product": "p",
            "statuses": ["invalid_artifact", "runtime_error", "procurement_failure"],
            "observed": 3,
            "unrun": 0,
            "passed": 0,
            "failed_tasks": 3,
            "runtime_errors": 1,
            "budget_exhausted": 0,
            "pass_at_1": 0.0,
            "pass_at_3": 0,
            "pass_all_3": 0,
            "reported_tokens": None,
            "reported_sessions": 0,
            "median_s": None,
            "previews": None,
        },
    ]


def test_missing_repeat_raises_value_error():
    rows = [row(repeat=1), row(repeat=3)]
    with pytest.raises(ValueError):
        summarize(rows)


def test_duplicate_repeat_raises_value_error():
    rows = [row(repeat=1), row(repeat=2), row(repeat=3), row(repeat=3)]
    with pytest.raises(ValueError):
        summarize(rows)


@pytest.mark.parametrize(
    "repeats",
    [(0, 1, 2), (1, 2, 4), (2, 3, True), (1, 2, False)],
)
def test_invalid_repeat_raises_value_error(repeats):
    rows = [row(repeat=repeat) for repeat in repeats]
    with pytest.raises(ValueError):
        summarize(rows)


@pytest.mark.parametrize("bad_status", [None, "PASS", "bogus"])
def test_invalid_status_raises_value_error(bad_status):
    rows = [
        row(repeat=1, status=bad_status),
        row(repeat=2),
        row(repeat=3),
    ]
    with pytest.raises(ValueError):
        summarize(rows)
