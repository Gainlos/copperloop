"""Run every bounded edit on an independent copy, including deliberate negatives."""

import json

from .dataset import materialize_real
from .edit import edit_board
from .grading import grade_edit, measure_edit


def verify_real(cases, root, version, kicad, cache):
    records = []
    for case in cases:
        folder = root / case.id
        folder.mkdir()
        materialize_real(case, folder, cache)
        base = folder / "before.kicad_pcb"
        task = case.task()
        results = []
        problems = []
        drc = json.loads(base.with_suffix(".drc.json").read_bytes())
        initial = grade_edit(base, base, task.plans[0], task, drc)
        if initial["passed"] or initial["score"]:
            problems.append("No-op earned credit")
        for i, plan in enumerate(task.plans, 1):
            candidate = folder / f"plan-{i:02d}.kicad_pcb"
            edit_board(base, candidate, plan)
            grade = measure_edit(candidate, base, plan, task)
            failed = sorted(k for k, v in grade["checks"].items() if not v)
            if i in case.solutions:
                wanted = []
            elif case.control:
                wanted = ["drc_clean", "locality"]
            elif case.guard and plan.clearance_mm < case.guard.gap_mm:
                wanted = ["via_gap"]
            else:
                wanted = ["minimum_coverage"]
            if failed != wanted or (
                case.control and (grade["unconnected"] != 1 or grade["errors"])
            ):
                problems.append(f"Plan {i} failed {failed}, expected {wanted}")
            results.append({"plan": plan.model_dump(), "grade": grade})
        records.append(
            {
                "id": case.id,
                "project": case.layout,
                "noop_score": initial["score"],
                "input_unconnected": initial["unconnected"],
                "target_pct": case.target,
                "plans": results,
                "problems": problems,
            }
        )
        print(case.id, "; ".join(problems) or "OK", flush=True)
    path = root / "verification.json"
    path.write_text(
        json.dumps(
            {
                "dataset": version,
                "kicad": kicad,
                "plan_count": sum(len(r["plans"]) for r in records),
                "cases": records,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Evidence: {path.as_uri()}")
    return int(any(r["problems"] for r in records))
