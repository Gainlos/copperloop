"""Offline contract checks for evaluation input messages and window tools."""

import json

import pytest

from copperloop.evaluation import inputs
from copperloop.evaluation.session import compact

WINDOW = [0.0, 0.0, 4.0, 4.0]


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


@pytest.fixture
def view():
    brief = {
        "ends": [[1.0, 1.0], [3.0, 3.0]],
        "window": WINDOW.copy(),
        "start": [[1.0, 1.0], [2.0, 1.0], [3.0, 3.0]],
        "pads": [[rect(0.8, 0.8, 1.2, 1.2)], [rect(2.8, 2.8, 3.2, 3.2)]],
        "width_mm": 0.25,
        "length_limit_mm": 12.0,
        "gap_limit_mm": 1.0,
    }
    return {
        "brief": brief,
        "reference": [[rect(0.0, 0.0, 4.0, 4.0)]],
        "blocked": [],
        "witness": {"private": "SECRET"},
    }


def test_initial_and_direct_maps(view):
    assert inputs.initial(view, "mcp") is None and inputs.initial(view, "region") is None
    for mode in ("legacy", "open"):
        assert inputs.initial(view, mode) == {
            "window": WINDOW,
            "reference": view["reference"],
            "blocked": [],
        }


def test_mcp_and_region_messages_hide_maps(view):
    for mode in ("mcp", "region"):
        text = inputs.message(view, mode, False)
        payload = json.loads(text.rsplit("\n", 1)[1])
        assert "SECRET" not in text and payload == view["brief"]
        assert "reference" not in payload and "blocked" not in payload


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            '{"tool":"inspect_region","bounds":[0,0,2,2]}',
            ("inspect_region", {"bounds": [0, 0, 2, 2]}),
        ),
        ('{"tool":"inspect_region","bounds":[0,0,2,2],"extra":1}', ("invalid", {})),
        ('{"tool":"inspect_region","bounds":[true,0,2,2]}', ("invalid", {})),
        ('{"tool":"inspect_region","bounds":[0,0,NaN,2]}', ("invalid", {})),
        ('{"tool":"inspect_window","area":"both","extra":1}', ("invalid", {})),
    ],
)
def test_parse_region_grammar(text, expected):
    assert inputs.parse(text) == expected


def test_window_tools_and_grid_contract(view):
    region = inputs.Window(view, "region", False)
    mcp = inputs.Window(view, "mcp", False)
    hybrid = inputs.Window(view, "region", True)
    direct = inputs.Window(view, "legacy", False)
    assert region.allows("inspect_region", {"bounds": WINDOW})
    assert not region.allows("inspect_window", {"area": "both"})
    assert not region.allows("propose_route", {})
    assert mcp.allows("inspect_window", {"area": "both"})
    assert not mcp.allows("inspect_window", {"area": "reference"})
    assert not mcp.allows("inspect_region", {"bounds": WINDOW})
    assert not mcp.allows("propose_route", {})
    assert not direct.allows("inspect_region", {"bounds": WINDOW}) and not direct.allows(
        "inspect_window", {"area": "both"}
    )
    assert hybrid.allows("propose_route", {})
    assert region.reply("propose_route", {}) == mcp.reply("propose_route", {}) == inputs.BAD
    error = {"error": "First inspect a single window covering both endpoints."}
    assert hybrid.reply("propose_route", {}) == error
    partial = [0.0, 0.0, 2.0, 2.0]
    assert hybrid.reply("inspect_region", {"bounds": partial})["window"] == partial
    assert hybrid.reply("propose_route", {}) == error
    hybrid.reply("inspect_region", {"bounds": WINDOW})
    assert isinstance(hybrid.reply("propose_route", {}).get("waypoints"), list)


def test_region_bad_bounds_and_map_chars(view):
    region = inputs.Window(view, "region", False)
    good = region.reply("inspect_region", {"bounds": [0.0, 0.0, 2.0, 2.0]})
    chars = region.map_chars
    assert region.reply("inspect_region", {"bounds": [-1.0, 0.0, 4.0, 4.0]}) == inputs.BAD
    assert region.latest == good and region.map_chars == chars
    base = len(compact(view["brief"]))
    for mode, tool, args in [
        ("mcp", "inspect_window", {"area": "both"}),
        ("region", "inspect_region", {"bounds": WINDOW}),
    ]:
        w = inputs.Window(view, mode, False)
        assert w.map_chars == base
        first = w.reply(tool, args)
        step = len(compact(first))
        assert w.map_chars == base + step and w.reply(tool, args) == first
        assert w.map_chars == base + 2 * step
