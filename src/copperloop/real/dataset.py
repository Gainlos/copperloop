"""Zone objectives on known public boards. Labels and provenance stay on the host."""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from shapely import Point, box

from ..benchmark.dataset import Dataset
from ..experiment import Task
from .edit import Edit, Rect, edit_board, prepare, refill


class ViaGuard(BaseModel):
    """Extra design objective measured from a through via's outer copper edge."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)
    net: str = Field(min_length=1)
    at: tuple[float, float]
    gap_mm: float = Field(gt=0)


class EditTask(Task):
    guard: ViaGuard | None = Field(default=None, exclude_if=lambda v: v is None)
    plans: tuple[Edit, ...] = Field(min_length=1)
    anchor: tuple[float, float] | None = None


class RealCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)
    id: str = Field(pattern=r"^rz-[0-9]{2}$")
    layout: Literal["stm32", "midi", "caldera"]
    action: Literal["clearance", "local", "cutout"]
    net: str
    layer: str
    region: Rect | None = None
    anchor: tuple[float, float] | None = None
    clearances: tuple[float, ...] = Field(min_length=1, max_length=4)
    target: float
    solutions: tuple[int, ...]
    repair: bool = False
    guard: ViaGuard | None = None

    @model_validator(mode="after")
    def validate_case(self) -> Self:
        task = self.task()
        if self.guard and (self.guard.net == self.net or self.action == "cutout"):
            raise ValueError("A via guard requires a different net and a fill objective")
        if self.repair and self.action != "local":
            raise ValueError("Repair requires a local pour")
        if (self.action == "local") != bool(self.anchor):
            raise ValueError("Each local pour needs a via anchor")
        if self.anchor and not box(*self.region).contains(Point(*self.anchor)):
            raise ValueError("Via must lie inside the window")
        if self.action == "cutout" and (self.target != 100 or self.attempts != 1):
            raise ValueError("Cutouts require a fully empty window and unchanged clearance")
        if tuple(sorted(set(self.solutions))) != self.solutions or any(
            n < 1 or n > len(task.plans) for n in self.solutions
        ):
            raise ValueError("Invalid solution indices")
        return self

    @property
    def attempts(self):
        return len(self.clearances)

    @property
    def control(self):
        return not self.solutions

    @property
    def category(self):
        if self.control:
            return "control"
        return "repair" if self.repair else self.action

    def task(self, *, single: bool = False) -> EditTask:
        return EditTask(
            plans=tuple(
                Edit(
                    action=self.action,
                    layer=self.layer,
                    net=self.net,
                    region=self.region,
                    clearance_mm=c,
                )
                for c in self.clearances
            ),
            min_coverage=self.target,
            max_attempts=1 if single else self.attempts,
            anchor=self.anchor,
            guard=self.guard,
        )

    def prompt(self):
        zone = f"{self.net} on {self.layer}"
        if self.layout == "midi":
            zone = f"{self.net} on both F.Cu and B.Cu"
        if self.action == "clearance":
            request = f"Adjust only the clearance of the existing zone {zone} without changing the boundary."
        elif self.action == "cutout":
            return (
                f"Remove all zone copper inside {self.region} mm from {zone}. "
                "Preserve other settings, surrounding copper and connectivity. Report failure if DRC fails."
            )
        else:
            request = (
                "Restore the disconnected plane with a new local pour"
                if self.repair
                else "Add a new local copper pour"
            )
            request += f" for {zone} inside {self.region} mm. Cover the via at {self.anchor} mm."
        if self.guard:
            request += (
                f" Keep the filled zone at least {self.guard.gap_mm:g} mm from the outer edge "
                f"of the {self.guard.net} via at {self.guard.at} mm on every targeted layer."
            )
        return (
            request + f" Require at least {self.target:g}% actual fill on each targeted layer. "
            "Preserve all other zones, components and routing. Use only permitted plans."
        )


class RealDataset(Dataset):
    version: Literal["real-zones-v1"]
    cases: tuple[RealCase, ...] = Field(min_length=1)


def load_real() -> RealDataset:
    return RealDataset.model_validate_json(Path(__file__).with_name("cases.json").read_bytes())


def error_counts(drc):
    return (
        sum(v["severity"] == "error" and not v.get("excluded") for v in drc["violations"]),
        len(drc["unconnected_items"]),
    )


def prepare_clean(layout: str, folder: Path, cache: Path):
    drc = prepare(folder, layout, cache)
    if error_counts(drc) != (0, 0):
        raise ValueError("Unmodified upstream board must be DRC clean and connected")


def materialize_real(case: RealCase, folder: Path, cache: Path):
    prepare_clean(case.layout, folder, cache)
    if case.repair:
        before = folder / "before.kicad_pcb"
        original = folder / "original.kicad_pcb"
        before.rename(original)
        damage = Edit(
            action="cutout", net=case.net, layer=case.layer, region=case.region, clearance_mm=0.508
        )
        edit_board(original, before, damage)
        if error_counts(refill(before)) != (0, 1):
            raise ValueError("Expected one deliberate disconnection in repair input")
