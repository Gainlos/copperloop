"""Private stdio MCP worker. The host, never the model, selects the workspace."""

import sys
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from .board import Pour, inspect_board, read_board, target_rect, write_candidate


def build_server(run: Path):
    server = FastMCP("CopperLoop", log_level="ERROR")
    source = run / "before.kicad_pcb"
    preview = run / "proposal.json"
    attempts = run / "attempts"
    inspected = False
    count = 0

    @server.tool()
    def inspect_pcb() -> dict:
        """Read outline bounds (mm), available pad nets and pad count. Call first."""
        nonlocal inspected
        info = inspect_board(source)
        inspected = True
        return info

    @server.tool()
    def preview_zone(
        net: Literal["GND"], layer: Literal["F.Cu", "B.Cu"], inset_mm: float, clearance_mm: float
    ) -> dict:
        """Preview one rectangular GND zone. Inset 0.5–5 mm; clearance 0.2–1 mm."""
        if not inspected:
            raise ValueError("Call inspect_pcb first")
        plan = Pour(net=net, layer=layer, inset_mm=inset_mm, clearance_mm=clearance_mm)
        rect = target_rect(read_board(source), plan)
        preview.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        return {"plan": plan.model_dump(), "bounds_mm": rect.bounds, "area_mm2": rect.area}

    @server.tool()
    def apply_zone() -> dict:
        """Request approval for a fresh copy. Read the returned grade before deciding what to do next."""
        nonlocal count
        if not preview.exists():
            raise ValueError("Call preview_zone first")
        plan = Pour.model_validate_json(preview.read_text(encoding="utf-8"))
        permit = run / "approved.json"
        if not permit.is_file() or Pour.model_validate_json(permit.read_bytes()) != plan:
            raise ValueError("No matching approval. Stop and ask for review.")
        folder = attempts / f"{count + 1:02d}"
        folder.mkdir(parents=True, exist_ok=False)
        write_candidate(source, folder / "after.kicad_pcb", plan)
        preview.rename(folder / preview.name)
        permit.rename(folder / permit.name)
        count += 1
        return {"attempt": count, "plan": plan.model_dump()}

    return server


if __name__ == "__main__":
    build_server(Path(sys.argv[1])).run(transport="stdio")
