"""Offline lane dispatch tests for the frozen E14 20k plan."""

import asyncio

from copperloop.evaluation import gate20, matrix
from copperloop.evaluation.breaker import REASON_CONSECUTIVE_MODEL, REASON_HTTP
from copperloop.evaluation.isolated import dispatch

PLAN = gate20.design(["E14"])
MODELS = [m["model"] for m in PLAN["models"]]
ITEMS = list(enumerate(matrix.schedule(PLAN), 1))


def row(item, status="passed", runtime=None, attempts=None):
    if attempts is None:
        attempts = [{"passed": True}] if status == "passed" else []
    return dict(
        item,
        status=status,
        runtime=runtime,
        attempts=attempts,
        submissions=len(attempts),
        events=[],
    )


def check_journal(journal, indices):
    assert sorted(i for i in journal if i > 0) == sorted(indices)
    assert sorted(-i for i in journal if i < 0) == sorted(indices)
    assert all(journal.index(i) < journal.index(-i) for i in indices)


def test_lanes_serial_per_model_and_bounded_by_jobs():
    jobs, active, peak = 2, 0, 0
    by_model, peaks, seen = {}, {}, []

    async def run_one(i, item, circuits):
        nonlocal active, peak
        model = item["model"]
        seen.append(i)
        active += 1
        by_model[model] = by_model.get(model, 0) + 1
        peaks[model] = max(peaks.get(model, 0), by_model[model])
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        by_model[model] -= 1
        return row(item)

    out = asyncio.run(dispatch(PLAN, MODELS, jobs, run_one))
    assert peak == jobs
    assert all(value == 1 for value in peaks.values())
    assert sorted(seen) == list(range(1, len(ITEMS) + 1))
    assert out["rows"] == [row(item) for _, item in ITEMS]
    check_journal(out["journal"], range(1, len(ITEMS) + 1))


def test_two_consecutive_empty_failures_block_only_one_model():
    admitted = MODELS[:3]
    excluded, target = MODELS[3], MODELS[0]
    counts, seen = {}, []

    async def run_one(i, item, circuits):
        seen.append(i)
        model = item["model"]
        counts[model] = counts.get(model, 0) + 1
        if model == target and counts[model] <= 2:
            return row(item, "runtime_error", "TimeoutError")
        return row(item)

    out = asyncio.run(dispatch(PLAN, admitted, 2, run_one))
    assert out["stopped"] == {target: REASON_CONSECUTIVE_MODEL}
    assert out["global_reason"] is None
    assert counts[target] == 2 and excluded not in counts
    for model in admitted[1:]:
        assert counts[model] == sum(item["model"] == model for _, item in ITEMS)
    target_ids = [i for i, item in ITEMS if item["model"] == target]
    positives = {i for i in out["journal"] if i > 0}
    assert positives & set(target_ids) == set(target_ids[:2])
    check_journal(out["journal"], seen)


def test_single_429_stops_global_new_dispatch():
    first, calls = MODELS[0], []

    async def run_one(i, item, circuits):
        calls.append(i)
        if item["provider"] == "rededa":
            return row(item, "runtime_error", "RedEDA request failed with HTTP 429")
        return row(item)

    out = asyncio.run(dispatch(PLAN, MODELS, 1, run_one))
    controls = [i for i, item in ITEMS if item["provider"] == "local"]
    first_live = next(i for i, item in ITEMS if item["model"] == first)
    assert calls == controls + [first_live]
    assert out["journal"] == [x for i in calls for x in (i, -i)]
    assert out["global_reason"] == REASON_HTTP
    assert out["stopped"] == {first: REASON_HTTP}
    assert len(out["rows"]) == len(calls)
