"""Declarative goals and host-side safety bounds for open local pours."""

from math import dist
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from shapely import Point, box

from ..real.dataset import ViaGuard
from ..real.edit import Edit
from ..scoring import Rubric
from .geometry import EDGE_MARGIN, SIDES, Layout


class OpenTask(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, strict=True)
    reference: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
    min_area_mm2: float = Field(gt=0, le=400)
    min_coverage: float = Field(gt=0, le=100)
    max_area_mm2: float = Field(gt=0, le=400)
    radius_mm: float = Field(ge=2, le=20)
    layer: Literal["auto", "F.Cu", "B.Cu"] = "auto"
    protect_net: str | None = Field(default=None, min_length=1, max_length=64)
    gap_mm: float | None = Field(default=None, gt=0, le=2)
    max_attempts: int = Field(default=3, ge=1, le=4)
    min_clearance_mm: float = Field(default=0.2, ge=0.2, le=0.8)
    max_clearance_mm: float = Field(default=0.8, ge=0.2, le=0.8)
    rubric: Rubric = Rubric()

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.min_area_mm2 > min(self.max_area_mm2, 2 * self.radius_mm**2):
            raise ValueError("Minimum copper area exceeds available space")
        if (self.protect_net is None) != (self.gap_mm is None) or self.protect_net == "GND":
            raise ValueError("Supply both a non-ground protected net and its via gap")
        if self.min_clearance_mm >= self.max_clearance_mm or self.rubric.preference:
            raise ValueError("Use an increasing clearance range and no layer bonus")
        return self

    def prompt(self):
        guard = (
            f" Keep the new copper at least {self.gap_mm:g} mm from the rim of the {self.protect_net} via nearest to the ground via."
            if self.protect_net
            else ""
        )
        return (
            f"Add a local GND pour at the through GND via closest to the footprint origin of {self.reference}. "
            f"Choose the rectangle and clearance so the connected piece at that via has at least "
            f"{self.min_area_mm2:g} mm² of fill and covers at least {self.min_coverage:g}% of your rectangle."
            + guard
            + " Preserve routing, other zones and connectivity."
        )

    def budget(self, attempts):
        if attempts and attempts[-1]["grade"]["passed"]:
            return 0
        return max(0, self.max_attempts - len(attempts))

    def targets(self, layout: Layout):
        anchor = layout.nearest(layout.locate(self.reference)["at"], "GND")
        guard = None
        if self.protect_net:
            guard = ViaGuard(
                net=self.protect_net,
                at=layout.nearest(anchor, self.protect_net),
                gap_mm=self.gap_mm,
            )
        return anchor, guard

    def validate_preview(self, plan: Edit, attempts: list, layout: Layout):
        if not self.budget(attempts) or any(
            plan == Edit.model_validate(a["plan"]) for a in attempts
        ):
            raise ValueError("No budget or repeated edit. Use a different untried proposal.")
        if (
            plan.action != "local"
            or plan.net != "GND"
            or plan.layer not in SIDES
            or self.layer not in ("auto", plan.layer)
        ):
            raise ValueError("Use a new GND rectangle on a permitted outer layer.")
        if not self.min_clearance_mm <= plan.clearance_mm <= self.max_clearance_mm:
            raise ValueError("Clearance is outside the task limits.")
        if any(abs(v) > 10000 or round(v, 3) != v for v in (*plan.region, plan.clearance_mm)):
            raise ValueError(
                "Use board coordinates and clearance with at most 3 decimal places in mm."
            )
        window = box(*plan.region)
        if not self.min_area_mm2 - 1e-8 <= window.area <= self.max_area_mm2 + 1e-8:
            raise ValueError(f"Rectangle area {window.area:g} mm² outside task limits.")
        anchor, guard = self.targets(layout)
        if not window.contains(Point(*anchor)):
            raise ValueError("The nearest GND via must lie inside your rectangle.")
        if any(dist(p, anchor) > self.radius_mm + 1e-9 for p in window.exterior.coords):
            raise ValueError("Every corner must be within radius_mm of the target GND via.")
        if (
            not layout.outline.covers(window)
            or layout.outline.boundary.distance(window) < EDGE_MARGIN
        ):
            raise ValueError(f"Stay at least {EDGE_MARGIN:g} mm inside the board perimeter.")
        return anchor, guard
