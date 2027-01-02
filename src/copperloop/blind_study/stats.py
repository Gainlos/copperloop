"""Aggregation utilities for blind-study trial summaries."""

from __future__ import annotations

import math
from statistics import median
from typing import Any

PERMITTED_STATUSES: frozenset[str] = frozenset(
    {
        "pass",
        "physical_failure",
        "electrical_failure",
        "procurement_failure",
        "invalid_artifact",
        "invalid_submission",
        "runtime_error",
        "budget_exhausted",
        "unrun",
    }
)

EXPECTED_REPEATS: tuple[int, int, int] = (1, 2, 3)


def _validate_optional_int(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Invalid {field}: {value!r}")
    return value


def _validate_optional_number(value: Any, field: str) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {field}: {value!r}")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"Invalid {field}: {value!r}")
    return value


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate sanitized blind-study trial rows by (arm, product)."""
    if not rows:
        return []

    grouped: dict[tuple[str, str], dict[int, dict[str, Any]]] = {}

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"Row must be a dict, got {type(row).__name__}")

        arm = row.get("arm")
        if not isinstance(arm, str):
            raise ValueError(f"Invalid arm: {arm!r}")

        product = row.get("product")
        if not isinstance(product, str):
            raise ValueError(f"Invalid product: {product!r}")

        repeat = row.get("repeat")
        if (
            isinstance(repeat, bool)
            or not isinstance(repeat, int)
            or repeat not in EXPECTED_REPEATS
        ):
            raise ValueError(f"Invalid repeat: {repeat!r}")

        status = row.get("status")
        if not isinstance(status, str) or status not in PERMITTED_STATUSES:
            raise ValueError(f"Invalid status: {status!r}")

        _validate_optional_number(row.get("elapsed_s"), "elapsed_s")
        _validate_optional_int(row.get("input_tokens"), "input_tokens")
        _validate_optional_int(row.get("output_tokens"), "output_tokens")
        _validate_optional_int(row.get("previews"), "previews")

        key = (arm, product)
        group = grouped.setdefault(key, {})
        if repeat in group:
            raise ValueError(f"Duplicate repeat {repeat} for {key!r}")
        group[repeat] = row

    summaries: list[dict[str, Any]] = []

    for key in sorted(grouped):
        arm, product = key
        group = grouped[key]
        if set(group) != set(EXPECTED_REPEATS):
            missing = sorted(set(EXPECTED_REPEATS) - set(group))
            raise ValueError(f"Missing repeat(s) {missing} for {key!r}")

        ordered_rows = [group[r] for r in EXPECTED_REPEATS]
        statuses = [r["status"] for r in ordered_rows]

        unrun = sum(1 for s in statuses if s == "unrun")
        observed = len(EXPECTED_REPEATS) - unrun
        passed = sum(1 for s in statuses if s == "pass")
        failed_tasks = observed - passed
        runtime_errors = sum(1 for s in statuses if s == "runtime_error")
        budget_exhausted = sum(1 for s in statuses if s == "budget_exhausted")

        if unrun > 0:
            pass_at_1: float | None = None
            pass_at_3: int | None = None
            pass_all_3: int | None = None
        else:
            pass_at_1 = passed / 3
            pass_at_3 = 1 if passed >= 1 else 0
            pass_all_3 = 1 if passed == 3 else 0

        observed_rows = [r for r in ordered_rows if r["status"] != "unrun"]

        token_totals = [
            r["input_tokens"] + r["output_tokens"]
            for r in observed_rows
            if r.get("input_tokens") is not None and r.get("output_tokens") is not None
        ]
        reported_sessions = len(token_totals)
        reported_tokens = sum(token_totals) if reported_sessions > 0 else None

        elapsed_values = [r["elapsed_s"] for r in observed_rows if r.get("elapsed_s") is not None]
        median_s = median(elapsed_values) if elapsed_values else None

        preview_values = [r["previews"] for r in observed_rows if r.get("previews") is not None]
        previews = sum(preview_values) if preview_values else None

        summaries.append(
            {
                "arm": arm,
                "product": product,
                "statuses": statuses,
                "observed": observed,
                "unrun": unrun,
                "passed": passed,
                "failed_tasks": failed_tasks,
                "runtime_errors": runtime_errors,
                "budget_exhausted": budget_exhausted,
                "pass_at_1": pass_at_1,
                "pass_at_3": pass_at_3,
                "pass_all_3": pass_all_3,
                "reported_tokens": reported_tokens,
                "reported_sessions": reported_sessions,
                "median_s": median_s,
                "previews": previews,
            }
        )

    return summaries
