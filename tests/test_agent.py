"""Pydantic AI and MCP use an actual subprocess. No credentials or KiCad needed."""

import asyncio
import json

import pytest

from copperloop.agent import execute, replay
from copperloop.board import Pour


@pytest.mark.parametrize("approval", [True, False])
def test_deferred_approval(bare, approval):
    folder = bare.parent
    before = bare.read_bytes()
    calls = []

    def decide(plan):
        calls.append(plan)
        assert not (folder / "after.kicad_pcb").exists()
        return approval

    result = asyncio.run(execute(folder, "test", Pour(), replay(Pour()), decide))
    assert result is approval and calls == [Pour()]
    assert bare.read_bytes() == before
    assert (folder / "after.kicad_pcb").exists() is approval
    trace = json.loads((folder / "trace.json").read_text())
    tools = [item["tool"] for item in trace if item.get("outcome") == "success"]
    assert tools == ["inspect_pcb", "preview_zone"] + (["apply_zone"] if approval else [])


def test_unexpected_proposal_never_reaches_approval(bare):
    wrong = replay(Pour(layer="B.Cu"))
    with pytest.raises(ValueError, match="conflicts"):
        asyncio.run(
            execute(bare.parent, "front only", Pour(), wrong, lambda _: pytest.fail("approved"))
        )
    assert not (bare.parent / "approved.json").exists()
    assert not (bare.parent / "after.kicad_pcb").exists()
