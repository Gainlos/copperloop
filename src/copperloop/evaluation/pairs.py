"""Within-board input contrasts. A stopped lane leaves unobserved, never failed, cells."""

from itertools import pairwise
from math import fsum

REGIMES = ("legacy", "open", "mcp", "region")


def _counts(planned, rows):
    return dict(
        planned=planned,
        observed=len(rows),
        remaining=planned - len(rows),
        complete=planned == len(rows),
        passed=sum(r["status"] == "passed" for r in rows),
        runtime_errors=sum(r["status"] == "runtime_error" for r in rows),
        budget_exhausted=sum(r["status"] == "budget_exhausted" for r in rows),
        submitted=sum(r["submissions"] > 0 for r in rows),
        input_tokens=sum(r["input_tokens"] for r in rows),
        output_tokens=sum(r["output_tokens"] for r in rows),
        elapsed_s=round(fsum(r["elapsed_s"] for r in rows), 3),
    )


def _mean(values):
    return round(fsum(values) / len(values), 3) if values else None


def _pair(left, right, a, b, k):
    common = sorted(a.keys() & b.keys())
    wins = losses = 0
    for i in common:
        old, new = a[i]["status"] == "passed", b[i]["status"] == "passed"
        wins += new and not old
        losses += old and not new
    return dict(
        left=left,
        right=right,
        matched=len(common),
        complete=len(common) == k,
        wins=wins,
        losses=losses,
        ties=len(common) - wins - losses,
        right_minus_left_chars=_mean([b[i]["map_chars"] - a[i]["map_chars"] for i in common]),
        right_minus_left_tokens=_mean(
            [b[i]["input_tokens"] - a[i]["input_tokens"] for i in common]
        ),
        pass_delta=round((wins - losses) / k, 6) if len(common) == k else None,
    )


def summarize(plan, rows):
    policies = [(name, name, 1) for name in plan["controls"]] + [
        (cfg["model"], arm, plan["k"]) for cfg in plan["models"] for arm in plan["arms"]
    ]
    groups = {
        (task, model, arm, regime): {}
        for task in plan["tasks"]
        for model, arm, _ in policies
        for regime in plan["regimes"]
    }
    for row in rows:
        key = tuple(row[name] for name in ("task", "model", "arm", "regime"))
        i = row["repeat"]
        k = 1 if row["arm"] in plan["controls"] else plan["k"]
        if (
            key not in groups
            or type(i) is not int
            or not 1 <= i <= k
            or i in groups[key]
            or row["status"] not in ("passed", "runtime_error", "budget_exhausted")
        ):
            raise ValueError("Unexpected or duplicate cell")
        groups[key][i] = row
    cells, pairs = [], []
    for task in plan["tasks"]:
        for model, arm, k in policies:
            base = dict(task=task, model=model, arm=arm)
            by_input = {}
            for regime in plan["regimes"]:
                group = groups[task, model, arm, regime]
                by_input[regime] = group
                counts = _counts(k, list(group.values()))
                p = counts["passed"]
                cells.append(
                    dict(
                        **base,
                        regime=regime,
                        **counts,
                        mean_map_chars=_mean([r["map_chars"] for r in group.values()]),
                        pass_at_1=round(p / k, 6) if len(group) == k else None,
                        pass_at_k=int(p > 0) if len(group) == k else None,
                        pass_all_k=int(p == k) if len(group) == k else None,
                    )
                )
            for a, b in pairwise(plan["regimes"]):
                pairs.append({**base, **_pair(a, b, by_input[a], by_input[b], k)})
    models = []
    for cfg in plan["models"]:
        model = cfg["model"]
        relevant = [c for c in cells if c["model"] == model]
        complete = [
            t for t in plan["tasks"] if all(not c["remaining"] for c in relevant if c["task"] == t)
        ]
        models.append(
            dict(
                model=model,
                complete_tasks=complete,
                **_counts(
                    sum(c["planned"] for c in relevant), [r for r in rows if r["model"] == model]
                ),
            )
        )
    return dict(
        overview=_counts(sum(c["planned"] for c in cells), rows),
        cells=cells,
        pairs=pairs,
        models=models,
    )
