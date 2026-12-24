"""Score evidence from the independent board verifier. Points never grant a pass."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .board import Pour

PHYSICAL_CHECKS = ("one_target_zone", "boundary_and_clearance", "drc_clean", "routing_preserved")


class Rubric(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    progress: int = Field(default=50, ge=0, le=100)
    threshold: int = Field(default=50, gt=0, le=100)
    preference: int = Field(default=0, ge=0, le=100)
    preferred_layer: Literal["F.Cu", "B.Cu"] | None = None

    @model_validator(mode="after")
    def validate_weights(self) -> Self:
        if self.progress + self.threshold + self.preference != 100:
            raise ValueError("Score weights must add up to 100")
        if bool(self.preference) != bool(self.preferred_layer):
            raise ValueError("A layer preference requires a nonzero weight and vice versa")
        return self

    def points(self, grade: dict, plan: Pour, target: float) -> dict:
        """Invalid geometry earns nothing. Only a passing board earns preference points."""
        checks = grade["checks"]
        valid = all(checks[name] for name in PHYSICAL_CHECKS)
        passed = valid and checks["minimum_coverage"]
        progress = min(grade["coverage_raw_pct"] / target, 1.0) if valid else 0
        parts = {
            "progress": round(self.progress * progress, 2),
            "threshold": self.threshold if passed else 0,
            "preference": self.preference if passed and plan.layer == self.preferred_layer else 0,
        }
        return {"points": parts, "score": round(sum(parts.values()), 2)}
