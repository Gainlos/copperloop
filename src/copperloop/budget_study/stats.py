from __future__ import annotations

import math
from statistics import median
from typing import Any

CAPS: tuple[int, ...] = (20000, 40000, 80000)
REPEATS: tuple[int, ...] = (1, 2, 3)
CAP_PAIRS: tuple[tuple[int, int], ...] = (
    (20000, 40000),
    (20000, 80000),
    (40000, 80000),
)
EXPECTED_SLOTS: frozenset[tuple[int, int]] = frozenset(
    (cap, repeat) for cap in CAPS for repeat in REPEATS
)
VALID_STATUSES: frozenset[str] = frozenset(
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


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_row(row: Any) -> tuple[str, str, int, int]:
    if not isinstance(row, dict):
        raise ValueError("Each row must be a dict")

    arm = row.get("arm")
    if not isinstance(arm, str) or not arm.strip():
        raise ValueError(f"Invalid arm: {arm!r}")

    product = row.get("product")
    if not isinstance(product, str) or not product.strip():
        raise ValueError(f"Invalid product: {product!r}")

    repeat = row.get("repeat")
    if not _is_int(repeat) or repeat not in REPEATS:
        raise ValueError(f"Invalid repeat: {repeat!r}")

    cap = row.get("cap")
    if not _is_int(cap) or cap not in CAPS:
        raise ValueError(f"Invalid cap: {cap!r}")

    status = row.get("status")
    if not isinstance(status, str) or status not in VALID_STATUSES:
        raise ValueError(f"Unknown status: {status!r}")

    participant = row.get("participant")
    if participant is not None and not isinstance(participant, str):
        raise ValueError(f"Invalid participant: {participant!r}")

    reason = row.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise ValueError(f"Invalid reason: {reason!r}")

    events = row.get("events")
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Each event must be a dict")
        tokens = event.get("tokens")
        if tokens is not None and (
            not isinstance(tokens, (list, tuple))
            or len(tokens) != 2
            or not _is_int(tokens[0])
            or not _is_int(tokens[1])
            or tokens[0] < 0
            or tokens[1] < 0
        ):
            raise ValueError(f"Invalid event tokens: {tokens!r}")

    elapsed_s = row.get("elapsed_s")
    if elapsed_s is not None and (
        not _is_number(elapsed_s) or not math.isfinite(elapsed_s) or elapsed_s < 0
    ):
        raise ValueError(f"Invalid elapsed_s: {elapsed_s!r}")

    previews = row.get("previews")
    if previews is not None and (not _is_int(previews) or previews < 0):
        raise ValueError(f"Invalid previews: {previews!r}")

    return arm, product, cap, repeat


def _aggregate(bucket: list[dict[str, Any]]) -> dict[str, Any]:
    observed = 0
    passed = 0
    delivered = 0
    runtime_errors = 0
    budget_exhausted = 0
    invalid_submissions = 0
    unrun = 0
    token_sum = 0
    has_reported_tokens = False
    missing_requests = 0
    requests = 0
    elapsed_values: list[float] = []
    previews_sum = 0

    for row in bucket:
        status = row["status"]
        if status == "unrun":
            unrun += 1
        else:
            observed += 1
            if status == "pass":
                passed += 1
            elif status == "runtime_error":
                runtime_errors += 1
            elif status == "budget_exhausted":
                budget_exhausted += 1
            elif status == "invalid_submission":
                invalid_submissions += 1
            if row.get("participant") == "delivered":
                delivered += 1
            elapsed_s = row.get("elapsed_s")
            if elapsed_s is not None:
                elapsed_values.append(float(elapsed_s))

        for event in row["events"]:
            requests += 1
            tokens = event.get("tokens")
            if tokens is None:
                missing_requests += 1
            else:
                has_reported_tokens = True
                token_sum += tokens[0] + tokens[1]

        previews = row.get("previews")
        if previews is not None:
            previews_sum += previews

    return {
        "observed": observed,
        "passed": passed,
        "delivered": delivered,
        "runtime_errors": runtime_errors,
        "budget_exhausted": budget_exhausted,
        "invalid_submissions": invalid_submissions,
        "unrun": unrun,
        "reported_tokens": token_sum if has_reported_tokens else None,
        "missing_requests": missing_requests,
        "requests": requests,
        "median_s": median(elapsed_values) if elapsed_values else None,
        "previews": previews_sum,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")

    slots_by_ap: dict[tuple[str, str], dict[tuple[int, int], dict[str, Any]]] = {}
    for row in rows:
        arm, product, cap, repeat = _validate_row(row)
        ap_key = (arm, product)
        slot_key = (cap, repeat)
        slot_map = slots_by_ap.setdefault(ap_key, {})
        if slot_key in slot_map:
            raise ValueError(f"Duplicate slot for {ap_key}: {slot_key}")
        slot_map[slot_key] = row

    for ap_key, slot_map in slots_by_ap.items():
        if slot_map.keys() != EXPECTED_SLOTS:
            missing = sorted(EXPECTED_SLOTS - slot_map.keys())
            raise ValueError(f"Missing slots for {ap_key}: {missing}")

    sorted_aps = sorted(slots_by_ap)

    groups: list[dict[str, Any]] = []
    for arm, product in sorted_aps:
        slot_map = slots_by_ap[(arm, product)]
        for cap in CAPS:
            bucket = [slot_map[(cap, repeat)] for repeat in REPEATS]
            agg = _aggregate(bucket)
            if agg["unrun"] > 0:
                pass_at_1 = None
                pass_at_3 = None
                pass_all_3 = None
            else:
                passed = agg["passed"]
                pass_at_1 = passed / 3
                pass_at_3 = int(passed > 0)
                pass_all_3 = int(passed == 3)
            groups.append(
                {
                    "arm": arm,
                    "product": product,
                    "cap": cap,
                    **agg,
                    "pass_at_1": pass_at_1,
                    "pass_at_3": pass_at_3,
                    "pass_all_3": pass_all_3,
                }
            )

    totals: list[dict[str, Any]] = []
    if sorted_aps:
        for cap in CAPS:
            bucket = [
                slots_by_ap[ap_key][(cap, repeat)] for ap_key in sorted_aps for repeat in REPEATS
            ]
            totals.append({"cap": cap, **_aggregate(bucket)})

    pairs: list[dict[str, Any]] = []
    for arm, product in sorted_aps:
        slot_map = slots_by_ap[(arm, product)]
        for left, right in CAP_PAIRS:
            wins = 0
            losses = 0
            ties = 0
            for repeat in REPEATS:
                left_status = slot_map[(left, repeat)]["status"]
                right_status = slot_map[(right, repeat)]["status"]
                if left_status == "unrun" or right_status == "unrun":
                    continue
                left_pass = left_status == "pass"
                right_pass = right_status == "pass"
                if right_pass and not left_pass:
                    wins += 1
                elif left_pass and not right_pass:
                    losses += 1
                else:
                    ties += 1
            n = wins + losses + ties
            pairs.append(
                {
                    "arm": arm,
                    "product": product,
                    "left": left,
                    "right": right,
                    "n": n,
                    "wins": wins,
                    "losses": losses,
                    "ties": ties,
                    "delta": (wins - losses) / 3 if n == 3 else None,
                }
            )

    return {
        "groups": groups,
        "totals": totals,
        "pairs": pairs,
    }
