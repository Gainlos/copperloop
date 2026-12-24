"""Generate PCB inputs deterministically. Keep reference labels outside the planner task."""

import math
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sexpdata import dumps

from ..board import Pour, child, children, read_board
from ..experiment import Task
from ..scoring import Rubric

# The source fixture uses KiCad 2024 numerical net IDs. Reroute entire nets through
# existing through-hole endpoints, then let KiCad 10 normalize the new board.
# Each entry gives back-side net IDs, outline expansion per edge and track width factor.
LAYOUTS = {
    "bridge": ((), 0, 1.0),
    "reverse": ((1, 2, 3, 4, 5, 6), 0, 1.0),
    "split": ((2, 4, 6), 0, 1.0),
    "compact": ((2, 5), -2, 1.30),
    "wide": ((1, 3, 5, 6), 4, 1.65),
    "balanced-a": ((2, 4, 6), 0, 1.0),
    "balanced-b": ((1, 3, 5), 0, 1.0),
}
SAMPLE = Path(__file__).parents[1] / "bridge.kicad_pcb"
DATASET = Path(__file__).with_name("cases.json")


def materialize(layout: str, dest: Path) -> None:
    back, margin, scale = LAYOUTS[layout]
    root = read_board(SAMPLE)
    rect = child(root, "gr_rect")
    for tag, shift in (("start", -margin), ("end", margin)):
        point = child(rect, tag)
        point[1] += shift
        point[2] += shift
    for seg in children(root, "segment"):
        if child(seg, "net")[1] in back:
            child(seg, "layer")[1] = "B.Cu"
        width = child(seg, "width")
        width[1] = round(width[1] * scale, 4)
    if layout in ("balanced-a", "balanced-b"):
        # Equal aggregate signal-track area on both layers. Individual clearances
        # and island removal still depend on the spatial distribution of tracks.
        for side in ("F.Cu", "B.Cu"):
            signals = [
                s
                for s in children(root, "segment")
                if child(s, "layer")[1] == side and child(s, "net")[1] != 1
            ]
            length = sum(math.dist(child(s, "start")[1:], child(s, "end")[1:]) for s in signals)
            for seg in signals:
                child(seg, "width")[1] = round(38 / length, 6)
    with dest.open("x", encoding="utf-8") as f:
        f.write(dumps(root) + "\n")


class Case(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, strict=True)

    id: str = Field(pattern=r"^cl-[0-9]{2}$")
    layout: str
    layers: tuple[Literal["F.Cu", "B.Cu"], ...] = Field(min_length=1, max_length=2)
    clearances: tuple[float, ...] = Field(min_length=1, max_length=4)
    inset: float
    target: float
    attempts: int
    rubric: Rubric = Rubric()
    solution_indices: tuple[int, ...]

    @model_validator(mode="after")
    def validate_definition(self) -> Self:
        if self.layout not in LAYOUTS:
            raise ValueError("Unknown layout")
        count = len(self.task().plans)
        if tuple(sorted(set(self.solution_indices))) != self.solution_indices or any(
            i < 1 or i > count for i in self.solution_indices
        ):
            raise ValueError("Solution indices must be unique, ascending and within the plan list")
        if self.attempts > count:
            raise ValueError("More attempts than plans")
        if self.control and count != self.attempts:
            raise ValueError("All control plans must be testable within budget")
        return self

    @property
    def control(self) -> bool:
        return not self.solution_indices

    @property
    def category(self) -> str:
        if self.control:
            return "control"
        return {1: "fixed", 2: "choice"}.get(len(self.task().plans), "search")

    def task(self, *, single: bool = False) -> Task:
        return Task(
            plans=tuple(
                Pour(layer=layer, clearance_mm=clearance, inset_mm=self.inset)
                for clearance in self.clearances
                for layer in self.layers
            ),
            min_coverage=self.target,
            max_attempts=1 if single else self.attempts,
            rubric=self.rubric,
        )

    def prompt(self) -> str:
        if self.rubric.preferred_layer:
            request = f"Add a rectangular GND zone, preferring {self.rubric.preferred_layer} when feasible."
        elif len(self.layers) == 1 and len(self.clearances) == 1:
            request = "Add a single rectangular GND zone using only the permitted configuration."
        elif len(self.layers) == 1:
            request = "Add a rectangular GND zone on the allowed side and choose the clearance."
        elif len(self.clearances) == 1:
            request = "Add a rectangular GND zone on either side while keeping clearance fixed."
        else:
            request = "Add a rectangular GND zone and choose both the layer and the clearance."
        return (
            f"{request} Keep the routing intact, use a {self.inset:g} mm edge inset "
            f"and achieve at least {self.target:g}% fill. Inspect the allowed plans before editing."
        )


class Dataset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    version: Literal["ground-pour-v1"]
    cases: tuple[Case, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ids(self) -> Self:
        if len({c.id for c in self.cases}) != len(self.cases):
            raise ValueError("Duplicate case ID")
        return self

    def select(self, ids: list[str]) -> list[Case]:
        by_id = {case.id: case for case in self.cases}
        unknown = set(ids) - by_id.keys()
        if unknown:
            raise ValueError(f"Unknown case IDs: {', '.join(sorted(unknown))}")
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate case selection")
        return [by_id[key] for key in ids] if ids else list(self.cases)


def load() -> Dataset:
    return Dataset.model_validate_json(DATASET.read_bytes())
