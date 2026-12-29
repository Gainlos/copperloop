"""Constrained edits of KiCad 10 normalized copies of the pinned boards."""

from pathlib import Path
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sexpdata import dumps, loads
from shapely import box, union_all

from ..board import child, children, polygon, read_board, refill
from .sources import copy_rules, read_source

Rect = tuple[float, float, float, float]


class Edit(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    action: Literal["clearance", "cutout", "local"]
    layer: Literal["F.Cu", "B.Cu", "In1.Cu", "In2.Cu"]
    net: Literal["GND", "+3V3", "/GND"]
    clearance_mm: float = Field(ge=0.15, le=1.2)
    region: Rect | None = None

    @model_validator(mode="after")
    def check_region(self) -> Self:
        if (self.action == "clearance") != (self.region is None):
            raise ValueError("Only cutout and local edits take a rectangle")
        if self.region:
            x, y, u, v = self.region
            if not (x < u and y < v):
                raise ValueError("Invalid rectangle")
        return self


def layers(zone) -> list[str]:
    return child(zone, "layers" if children(zone, "layers") else "layer")[1:]


def clearance(zone):
    return child(child(zone, "connect_pads"), "clearance")[1]


def planes(root):
    """Exclude generated teardrops. Reject ambiguous identities."""
    zones = {}
    for z in children(root, "zone"):
        if children(z, "attr") and children(child(z, "attr"), "teardrop"):
            continue
        key = child(z, "uuid")[1]
        if key in zones:
            raise ValueError("Duplicate zone UUID")
        zones[key] = z
    return zones


def copper_planes(root):
    """Keep rule areas in the board and integrity checks, outside editable net queries."""
    return ((k, z) for k, z in planes(root).items() if not children(z, "keepout"))


def select(root, plan: Edit):
    matches = [
        z
        for _, z in copper_planes(root)
        if child(z, "net")[1] == plan.net and plan.layer in layers(z)
    ]
    if len(matches) != 1:
        raise ValueError("Expected one matching plane on the named net and layer")
    return matches[0]


def fill(zone, layer):
    return union_all(
        [polygon(p) for p in children(zone, "filled_polygon") if child(p, "layer")[1] == layer]
    )


def describe(root):
    return {
        "zones": [
            {
                "uuid": k,
                "net": child(z, "net")[1],
                "layers": layers(z),
                "clearance_mm": clearance(z),
                "bounds_mm": polygon(children(z, "polygon")[0]).bounds,
            }
            for k, z in copper_planes(root)
        ],
        "footprints": len(children(root, "footprint")),
        "vias": len(children(root, "via")),
    }


def rectangle(region: Rect):
    x, y, u, v = region
    return loads(f"(polygon (pts (xy {x} {y})(xy {u} {y})(xy {u} {v})(xy {x} {v})))")


def edit_board(before: Path, after: Path, plan: Edit):
    root = read_board(before)
    if plan.action == "local":
        # Keep only islands KiCad considers connected. Existing zones are untouched.
        zone = loads(f'''(zone (net "{plan.net}") (layer "{plan.layer}") (uuid "{uuid4()}")
           (hatch edge 0.5) (priority 1) (connect_pads yes (clearance {plan.clearance_mm}))
           (min_thickness 0.25) (fill yes (thermal_gap 0.4) (thermal_bridge_width 0.4)
           (island_removal_mode 0)))''')
        zone.append(rectangle(plan.region))
        root.append(zone)
    else:
        zone = select(root, plan)
        # Retain cached fill until KiCad --refill-zones. Removing it early can
        # regenerate pad teardrops that a plane would otherwise suppress.
        if plan.action == "cutout":
            if clearance(zone) != plan.clearance_mm or not polygon(
                child(zone, "polygon")
            ).contains_properly(box(*plan.region)):
                raise ValueError("Cutout must be internal and preserve clearance")
            zone.append(rectangle(plan.region))
        else:
            child(child(zone, "connect_pads"), "clearance")[1] = plan.clearance_mm
    with after.open("x", encoding="utf-8") as f:
        f.write(dumps(root) + "\n")
    copy_rules(before, after)


def prepare(folder: Path, project: str, cache: Path):
    files = read_source(project, cache)
    path = folder / "before.kicad_pcb"
    path.write_bytes(files[".kicad_pcb"])
    if ".kicad_pro" in files:
        path.with_suffix(".kicad_pro").write_bytes(files[".kicad_pro"])
    (folder / "UPSTREAM-LICENSE").write_bytes(files["license"])
    # Legacy boards acquire additional layer aliases during the second save.
    refill(path)
    return refill(path)
