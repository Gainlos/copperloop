"""Exhaustively check labels with KiCad. This code never runs in the agent loop."""

import json
from pathlib import Path

from ..board import inspect_board, write_candidate
from ..experiment import measure
from ..scoring import PHYSICAL_CHECKS
from .dataset import Case, materialize


def check_case(case: Case, folder: Path) -> dict:
    folder.mkdir()
    base = folder / "before.kicad_pcb"
    materialize(case.layout, base)
    task = case.task()
    initial = measure(base, base, task.plans[0], task)
    inspect_board(base)
    problems = []
    if not initial["checks"]["drc_clean"] or initial["passed"] or initial["score"]:
        problems.append("invalid baseline")
    results = []
    for i, plan in enumerate(task.plans, 1):
        candidate = folder / f"plan-{i:02d}.kicad_pcb"
        write_candidate(base, candidate, plan)
        grade = measure(candidate, base, plan, task)
        if not all(grade["checks"][check] for check in PHYSICAL_CHECKS):
            problems.append(f"invalid board for plan {i}")
        results.append(
            {
                "layer": plan.layer,
                "clearance_mm": plan.clearance_mm,
                "coverage_pct": grade["coverage_pct"],
                "passed": grade["passed"],
                "score": grade["score"],
            }
        )
    observed = tuple(i for i, r in enumerate(results, 1) if r["passed"])
    if observed != case.solution_indices:
        problems.append(f"expected passing plans {case.solution_indices}, found {observed}")
    return {
        "id": case.id,
        "layout": case.layout,
        "target_pct": case.target,
        "inset_mm": case.inset,
        "solutions": len(observed),
        "plans": results,
        "problems": problems,
    }


def verify(cases: list[Case], root: Path, version: str, kicad: str) -> int:
    records = []
    for case in cases:
        row = check_case(case, root / case.id)
        records.append(row)
        status = ", ".join(row["problems"]) or "OK"
        print(f"{case.id}  {row['solutions']}/{len(row['plans'])} pass  {status}", flush=True)
    count = sum(len(row["plans"]) for row in records)
    result = {"dataset": version, "kicad": kicad, "plan_count": count, "cases": records}
    path = root / "verification.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{count} measured plans · {path.as_uri()}")
    return int(any(row["problems"] for row in records))
