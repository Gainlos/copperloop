"""Private stdio MCP worker. The host, never the model, selects the workspace."""

import sys
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from .board import Pour, inspect_board, read_board, target_rect, write_candidate
from .planning.geometry import Layout
from .real.edit import Edit, describe, edit_board, select


def build_server(run: Path, *, real: bool = False, spatial: bool = False):
    real = real or spatial
    kind = Edit if real else Pour
    server = FastMCP("CopperLoop", log_level="ERROR")
    source = run / "before.kicad_pcb"
    preview = run / "proposal.json"
    attempts = run / "attempts"
    layout = Layout(read_board(source)) if spatial else None
    inspected = False
    count = 0

    @server.tool()
    def inspect_pcb() -> dict:
        """Inspect the input PCB and task constraints in mm. Call first."""
        nonlocal inspected
        if layout:
            info = layout.info
        else:
            info = describe(read_board(source)) if real else inspect_board(source)
        inspected = True
        return info

    if spatial:

        @server.tool()
        def locate_component(reference: str, include_pads: bool = False) -> dict:
            """Find the component origin by reference (mm), optionally include up to 12 pads."""
            details = layout.locate(reference)
            if not include_pads:
                details.pop("pads")
            return details

        @server.tool()
        def find_vias(
            x: float, y: float, net: str | None = None, radius_mm: float | None = None
        ) -> dict:
            """Get up to 4 nearest through vias by center distance. Omit radius to search the board."""
            return layout.near((x, y), net, radius_mm)

        @server.tool()
        def inspect_region(region: list[float], clearance_mm: float = 0.25) -> dict:
            """Compare F.Cu/B.Cu obstacles in [xmin,ymin,xmax,ymax] mm. Pad, track and via estimates, not final fill."""
            return layout.region(region, clearance_mm)

    def preview_plan(plan):
        if not inspected:
            raise ValueError("Call inspect_pcb first")
        preview.unlink(missing_ok=True)
        if real:
            reference = None if plan.action == "local" else select(read_board(source), plan)
            details = {"existing_zone": reference is not None}
        else:
            rect = target_rect(read_board(source), plan)
            details = {"bounds_mm": rect.bounds, "area_mm2": rect.area}
        preview.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        return {"plan": plan.model_dump(), **details}

    if spatial:

        @server.tool(name="preview_zone")
        def preview_local(
            action: Literal["local"],
            net: Literal["GND"],
            layer: Literal["F.Cu", "B.Cu"],
            region: list[float],
            clearance_mm: float,
        ) -> dict:
            """Preview your own GND rectangle [xmin,ymin,xmax,ymax] and clearance in mm, up to 3 decimals."""
            return preview_plan(
                Edit(action=action, net=net, layer=layer, region=region, clearance_mm=clearance_mm)
            )
    elif real:

        @server.tool(name="preview_zone")
        def preview_edit(
            action: Literal["local", "cutout", "clearance"],
            net: str,
            layer: str,
            clearance_mm: float,
            region: list[float] | None = None,
        ) -> dict:
            """Preview a permitted zone edit. Region is [xmin,ymin,xmax,ymax] mm or null for clearance."""
            return preview_plan(
                Edit(action=action, net=net, layer=layer, clearance_mm=clearance_mm, region=region)
            )
    else:

        @server.tool()
        def preview_zone(
            net: Literal["GND"],
            layer: Literal["F.Cu", "B.Cu"],
            inset_mm: float,
            clearance_mm: float,
        ) -> dict:
            """Preview one rectangular GND zone. Inset 0.5–5 mm, clearance 0.2–1 mm."""
            return preview_plan(
                Pour(net=net, layer=layer, inset_mm=inset_mm, clearance_mm=clearance_mm)
            )

    @server.tool()
    def apply_zone() -> dict:
        """Request approval for a fresh copy. Read the returned grade before deciding what to do next."""
        nonlocal count
        if not preview.exists():
            raise ValueError("Call preview_zone first")
        plan = kind.model_validate_json(preview.read_text(encoding="utf-8"))
        permit = run / "approved.json"
        if not permit.is_file() or kind.model_validate_json(permit.read_bytes()) != plan:
            raise ValueError("No matching approval. Stop and ask for review.")
        folder = attempts / f"{count + 1:02d}"
        folder.mkdir(parents=True, exist_ok=False)
        writer = edit_board if real else write_candidate
        writer(source, folder / "after.kicad_pcb", plan)
        preview.rename(folder / preview.name)
        permit.rename(folder / permit.name)
        count += 1
        return {"attempt": count, "plan": plan.model_dump()}

    return server


if __name__ == "__main__":
    build_server(
        Path(sys.argv[1]), real="--real" in sys.argv[2:], spatial="--spatial" in sys.argv[2:]
    ).run(transport="stdio")
