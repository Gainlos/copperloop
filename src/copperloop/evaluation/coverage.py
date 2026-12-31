"""Coverage accounting for model-specific breaker evaluation studies."""

from math import fsum

from .matrix import schedule
from .metrics import CONTROL_ARMS, _normalize, summarize

_ID_KEYS = (
    "provider",
    "model",
    "api_protocol",
    "reasoning_effort",
    "arm",
    "regime",
    "split",
    "project",
    "task",
    "repeat",
)
_MODEL_KEYS = _ID_KEYS[:4]


def _ident(row: dict) -> tuple:
    return tuple(row[k] for k in _ID_KEYS)


def _counts(planned: int, rows: list[dict]) -> dict:
    in_tok = sum(r["input_tokens"] for r in rows)
    out_tok = sum(r["output_tokens"] for r in rows)
    return {
        "planned": planned,
        "observed": len(rows),
        "remaining": planned - len(rows),
        "complete": len(rows) == planned,
        "passed": sum(r["status"] == "passed" for r in rows),
        "runtime_errors": sum(r["status"] == "runtime_error" for r in rows),
        "budget_exhausted": sum(r["status"] == "budget_exhausted" for r in rows),
        "budget_exhausted_no_submissions": sum(
            r["status"] == "budget_exhausted" and not r["outcomes"] for r in rows
        ),
        "submissions": sum(len(r["outcomes"]) for r in rows),
        "submitted_sessions": sum(bool(r["outcomes"]) for r in rows),
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": in_tok + out_tok,
        "elapsed_s": fsum(r["elapsed_s"] for r in rows),
    }


def _unit(
    plan: dict, planned: list[dict], obs_by_id: dict, raw_by_id: dict
) -> tuple[dict, list[dict]]:
    tasks_meta = plan["tasks"]
    task_order = list(tasks_meta)
    p_by_task = {t: [] for t in task_order}
    for item in planned:
        p_by_task[item["task"]].append(_ident(item))
    obs_rows = [obs_by_id[i] for item in planned if (i := _ident(item)) in obs_by_id]
    eligible, tasks_out, complete_tasks, incomplete_tasks = [], {}, [], []
    for t in task_order:
        ids = p_by_task[t]
        obs = [obs_by_id[i] for i in ids if i in obs_by_id]
        if ids and len(obs) == len(ids):
            complete_tasks.append(t)
            eligible.extend(raw_by_id[i] for i in ids)
        elif ids:
            incomplete_tasks.append(t)
        tasks_out[t] = {
            "task": t,
            "project": tasks_meta[t]["project"],
            "split": tasks_meta[t]["split"],
            "planned": len(ids),
            "observed": len(obs),
            "remaining": len(ids) - len(obs),
            "complete": len(obs) == len(ids),
        }
    splits_out = {}
    for s in dict.fromkeys(c["split"] for c in tasks_meta.values()):
        st = [t for t in task_order if tasks_meta[t]["split"] == s]
        p_n, o_n = (
            sum(tasks_out[t]["planned"] for t in st),
            sum(tasks_out[t]["observed"] for t in st),
        )
        splits_out[s] = {
            "planned_tasks": st,
            "complete_tasks": [t for t in st if t in complete_tasks],
            "incomplete_tasks": [t for t in st if t in incomplete_tasks],
            "planned": p_n,
            "observed": o_n,
            "remaining": p_n - o_n,
            "complete": o_n == p_n,
        }
    return {
        **_counts(len(planned), obs_rows),
        "eligible_sessions": len(eligible),
        "complete_tasks": complete_tasks,
        "incomplete_tasks": incomplete_tasks,
        "splits": splits_out,
        "tasks": tasks_out,
    }, eligible


def coverage(plan: dict, rows: list[dict]) -> dict:
    """Summarize breaker-study coverage and eligible cross-arm/regime metrics."""
    if not isinstance(plan, dict) or type(plan.get("k")) is not int or plan["k"] < 1:
        raise ValueError("Invalid evaluation plan")
    k = plan["k"]
    try:
        planned = list(schedule(plan))
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid evaluation plan") from exc
    planned_ids = {_ident(item) for item in planned}
    if len(planned_ids) != len(planned):
        raise ValueError("Duplicate scheduled session in plan")
    normalized = _normalize(rows, k)
    obs_by_id, raw_by_id = {}, {}
    for norm, raw in zip(normalized, rows, strict=True):
        ident = _ident(norm)
        if ident not in planned_ids:
            raise ValueError(f"Unexpected session identity for task {norm['task']!r}")
        obs_by_id[ident], raw_by_id[ident] = norm, raw
    controls, eligible = _unit(
        plan, [p for p in planned if p["arm"] in CONTROL_ARMS], obs_by_id, raw_by_id
    )
    models = []
    for cfg in plan["models"]:
        mkey = tuple(cfg[f] for f in _MODEL_KEYS)
        mp = [
            p
            for p in planned
            if p["arm"] not in CONTROL_ARMS and tuple(p[f] for f in _MODEL_KEYS) == mkey
        ]
        entry, meligible = _unit(plan, mp, obs_by_id, raw_by_id)
        models.append({**{f: cfg[f] for f in _MODEL_KEYS}, **entry})
        eligible.extend(meligible)
    splits = {}
    for s in dict.fromkeys(c["split"] for c in plan["tasks"].values()):
        units = ([controls] if controls["splits"][s]["planned"] else []) + [
            m for m in models if m["splits"][s]["planned"]
        ]
        p_n = sum(u["splits"][s]["planned"] for u in units)
        o_n = sum(u["splits"][s]["observed"] for u in units)
        splits[s] = {
            "tasks": [t for t, c in plan["tasks"].items() if c["split"] == s],
            "planned": p_n,
            "observed": o_n,
            "remaining": p_n - o_n,
            "complete": o_n == p_n,
            "matched": len({tuple(u["splits"][s]["complete_tasks"]) for u in units}) <= 1,
            "incomplete_models": [m["model"] for m in models if m["splits"][s]["incomplete_tasks"]],
        }
    return {
        "protocol": plan.get("protocol"),
        "k": k,
        "overview": {
            **_counts(len(planned), normalized),
            "eligible_sessions": len(eligible),
            "excluded_sessions": len(normalized) - len(eligible),
            "matched": all(s["matched"] for s in splits.values()),
        },
        "controls": controls,
        "models": models,
        "splits": splits,
        "statistics": summarize(eligible, k),
    }
