"""Synthetic development sweep. Print aggregate counts and optional raw gate data.

UV_NO_CONFIG=1 UV_OFFLINE=1 uv run --frozen --no-sync python -B -m copperloop.comparator.reference
Append --raw for rows of all 15,000 design/load pairs in the JSON stream.

Each challenge requires the TLV7041DBVR. Count resistor edits from the original
push-pull 100 / 100 / 330 / absent circuit after that mandatory substitution.
A load and current cap are a fixture, not extra circuit variables. The same
component choices must pass every fixture in a shared-BOM challenge. These
are discrete design selections and settled endpoints, not distinct products.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from itertools import product

from . import behavior, orders

BASE = (100, 100, 330, 0)
COSTS = (0.10, 0.12, 0.15, 0.18, 0.22, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50)
STANDARD = (
    (behavior.PUSH, 0),
    (behavior.DRAIN, 0),
    (behavior.DRAIN, 10),
    (behavior.DRAIN, 100),
    (behavior.DRAIN, 2.2),
)
CHALLENGES = {
    "pullup": ((100, 0.50),),
    "feedback": ((47, 0.50),),
    "divider": ((47, 0.22),),
    "impossible_single": ((47, 0.18),),
    "shared_three": ((68, 0.18), (220, 0.18)),
    "shared_one": ((47, 0.25), (220, 0.25)),
    "shared_conflict": ((47, 0.25), (220, 0.15)),
    "quiet": ((100, 0.12),),
    "sleep": ((220, 0.10),),
    "all_five": tuple((load, 0.25) for load in behavior.LOADS),
}


def _mask(parts):
    return (
        "+".join(k for k, a, b in zip(("Rt", "Rb", "Rf", "Ru"), BASE, parts, strict=True) if a != b)
        or "none"
    )


def _size(parts):
    return sum(a != b for a, b in zip(parts, BASE, strict=True))


def _standard():
    controls = []
    for name, ru in STANDARD:
        design = [name, *BASE[:3], ru]
        result = behavior.assess(design)
        result.pop("witnesses")
        controls.append(dict(design=design, **result))
    return controls


def _sweep(raw):
    pool = {}
    counts = Counter()
    design_count = 0
    catalog = tuple(
        product(behavior.DIVIDERS, behavior.DIVIDERS, behavior.FEEDBACK, behavior.PULLUPS)
    )
    if len(set(catalog)) != 3000:
        raise ArithmeticError("catalog")
    for load in behavior.LOADS:
        electrical = {}
        for recipe in catalog:
            design_count += 1
            # Changing a cap on the sink current cannot change the physical data.
            # Reuse the other seven checks and exact-replay any near-boundary row.
            y = behavior._assess([behavior.DRAIN, *recipe], load, 0.5, detail=False)
            counts[load] += y["count"]
            failures = [k for k, v in y["checks"].items() if k != "sink" and not v]
            maximum = y["bounds"]["sink_ma"][1]
            if not failures:
                electrical[recipe] = maximum
            if raw is not None:
                raw.append(
                    dict(
                        load_k=load,
                        parts_k=list(recipe),
                        count=y["count"],
                        failed_except_sink=failures,
                        bounds=y["bounds"],
                    )
                )
        pool[load] = electrical
    return pool, dict(counts), design_count


def _selection(pool, load, limit):
    selected = set()
    for recipe, peak in pool[load].items():
        if abs(peak - limit) <= 1e-10:
            fits = behavior.assess([behavior.DRAIN, *recipe], load, limit)["checks"]["sink"]
        else:
            fits = peak <= limit
        if fits:
            selected.add(recipe)
    return selected


def _statistics(selected):
    edits = Counter(_size(p) for p in selected)
    return dict(
        passed=len(selected),
        minimal_resistor_edits=min(edits, default=None),
        by_resistor_edits=[edits[i] for i in range(5)],
        by_changed_components=dict(sorted(Counter(_mask(p) for p in selected).items())),
    )


def _joint(pool, fixtures):
    sets = [_selection(pool, load, limit) for load, limit in fixtures]
    joint = set.intersection(*sets)
    noncurrent = set.intersection(*(set(pool[load]) for load, _ in fixtures))
    board = min(joint, key=lambda r: (_size(r), r), default=None)
    if board is not None:
        for load, limit in fixtures:
            if behavior.assess([behavior.DRAIN, *board], load, limit)["status"] != "pass":
                raise ArithmeticError("witness")
    return dict(
        fixtures=[
            dict(
                load_k=load,
                current_limit_ma=limit,
                individual_passes=len(selected),
                possible_ru_k=sorted({r[-1] for r in selected}),
            )
            for (load, limit), selected in zip(fixtures, sets, strict=True)
        ],
        common_before_sink=len(noncurrent),
        minimal_worst_sink_excess_ma=min(
            (max(pool[load][r] - cap for load, cap in fixtures) for r in noncurrent), default=None
        ),
        sample_minimal_edit_design=[behavior.DRAIN, *board] if board is not None else None,
        **_statistics(joint),
    )


def study(*, raw: bool = False) -> dict:
    if type(raw) is not bool:
        raise ValueError("raw")
    rows = [] if raw else None
    pool, counts, design_count = _sweep(rows)
    loads = []
    for load, eligible in pool.items():
        by_cap = []
        for limit in COSTS:
            chosen = _selection(pool, load, limit)
            by_cap.append(dict(limit_ma=limit, **_statistics(chosen)))
        loads.append(
            dict(
                load_k=load,
                total_endpoint_evaluations=counts[load],
                noncurrent_passes=len(eligible),
                min_peak_ma_by_max_edits=[
                    min((value for p, value in eligible.items() if _size(p) <= cap), default=None)
                    for cap in range(5)
                ],
                current_sweep=by_cap,
            )
        )
    portfolio = {}
    for k, keys in orders.ORDERS.items():
        conditions = tuple(orders.FIXTURES[t] for t in keys)
        if CHALLENGES[orders.MAP[k]] != conditions:
            raise ArithmeticError("order_definition")
        for parts in set.intersection(*(_selection(pool, *c) for c in conditions)):
            portfolio.setdefault(parts, []).append(k)
    best = min(portfolio, key=lambda r: (-len(portfolio[r]), _size(r), r))
    result = dict(
        fixed_solution=dict(
            maximum=len(portfolio[best]),
            design=[behavior.DRAIN, *best],
            covered=portfolio[best],
            counts={
                str(n): sum(len(v) == n for v in portfolio.values())
                for n in range(1, len(orders.ORDERS) + 1)
            },
            none=3000 - len(portfolio),
        ),
        family="synthetic settled inversion at discrete endpoints",
        required_part=behavior.DRAIN,
        reference_parts_k=list(BASE),
        variable_order=["Rt", "Rb", "Rf", "Ru"],
        current_unit="mA",
        candidate_recipes=3000,
        recipe_load_pairs=design_count,
        total_endpoint_evaluations=sum(counts.values()),
        controls=_standard(),
        loads=loads,
        orders={label: _joint(pool, fixtures) for label, fixtures in CHALLENGES.items()},
    )
    if raw:
        result["rows"] = rows
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", action="store_true")
    print(json.dumps(study(raw=parser.parse_args().raw), allow_nan=False, indent=2))
