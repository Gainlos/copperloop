"""Task constraints and independent measurements shared by the host and the report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .board import Pour, grade, read_board, refill, target_rect
from .real.edit import Edit
from .scoring import Rubric

if TYPE_CHECKING:
    from .planning.objective import OpenTask


class Task(BaseModel):
    """Finite, operator-approved search space. The planner cannot edit this object."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    plans: tuple[Pour, ...] = Field(min_length=1)
    min_coverage: float = Field(default=80, gt=0, le=100)
    max_attempts: int = Field(default=3, ge=1, le=4)

    rubric: Rubric = Rubric()

    @model_validator(mode="after")
    def validate_plans(self):
        if len(set(self.plans)) != len(self.plans):
            raise ValueError("Duplicate permitted plan")
        if self.rubric.preferred_layer and self.rubric.preferred_layer not in {
            p.layer for p in self.plans
        }:
            raise ValueError("Preferred layer must be allowed")
        return self

    def remaining(self, attempts: list[dict]) -> list[Pour | Edit]:
        tried = [attempt["plan"] for attempt in attempts]
        return [plan for plan in self.plans if plan.model_dump(mode="json") not in tried]

    def budget(self, attempts: list[dict]) -> int:
        if attempts and attempts[-1]["grade"]["passed"]:
            return 0
        return min(self.max_attempts - len(attempts), len(self.remaining(attempts)))

    def validate_preview(self, plan: Pour | Edit, attempts: list[dict]):
        if plan not in self.plans:
            raise ValueError(
                "Preview conflicts with task constraints. Use only the permitted plans."
            )
        if not self.budget(attempts) or plan not in self.remaining(attempts):
            raise ValueError("No budget for this plan. Do not repeat a graded proposal.")


def measure(board: Path, source: Path, plan: Pour, task: Task) -> dict:
    """Always derive the target from the original, and the fill from the saved artifact."""
    if plan not in task.plans:
        raise ValueError("Cannot score an unauthorized proposal")
    drc = refill(board)
    result = grade(
        board,
        plan,
        target_rect(read_board(source), plan),
        drc,
        min_coverage=task.min_coverage,
        original=source,
    )
    return {**result, **task.rubric.points(result, plan, task.min_coverage)}


def record_attempt(
    run: Path, task: Task | OpenTask, previous: list[dict], plan: Pour | Edit
) -> dict:
    number = len(previous) + 1
    folder = run / "attempts" / f"{number:02d}"
    if isinstance(plan, Edit):
        from .real.grading import measure_edit

        score = measure_edit(folder / "after.kicad_pcb", run / "before.kicad_pcb", plan, task)
    else:
        score = measure(folder / "after.kicad_pcb", run / "before.kicad_pcb", plan, task)
    record = {
        "attempt": number,
        "plan": plan.model_dump(mode="json"),
        "grade": score,
        "failed_checks": [k for k, ok in score["checks"].items() if not ok],
        "required_coverage_pct": task.min_coverage,
    }
    record["attempts_remaining"] = task.budget([*previous, record])
    (folder / "grade.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record
