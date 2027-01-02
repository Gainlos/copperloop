"""A single local edit, or a reason to hand the order back for review."""

from dataclasses import dataclass, field


@dataclass
class Edit:
    method: str
    reason: str
    candidate: dict[str, bytes] | None = None
    changes: list[dict] = field(default_factory=list)
    cost: dict = field(default_factory=dict)
