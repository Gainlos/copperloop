"""Exercise free geometry, saved artifacts and MCP. No external model or network."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from sexpdata import dumps, loads
from shapely import Point

from copperloop.agent import execute
from copperloop.benchmark.metrics import aggregate
from copperloop.board import child, children, kicad, read_board
from copperloop.cli import main
from copperloop.planning.dataset import load_open
from copperloop.planning.geometry import Layout, perimeter
from copperloop.planning.objective import OpenTask
from copperloop.planning.policy import spatial_policy
from copperloop.real.edit import Edit, edit_board, select
from copperloop.real.grading import grade_edit
from copperloop.real.sources import DEFAULT_CACHE, SOURCES

DOCS = Path(__file__).parents[1] / "docs" / "planning"
CLEAN = {"violations": [], "unconnected_items": []}
BOARD = """(kicad_pcb
 (layers (0 "F.Cu" signal) (2 "B.Cu" signal))
 (gr_line (start 2 0)(end 14 0)(layer "Edge.Cuts"))
 (gr_line (start 14 0)(end 14 14)(layer "Edge.Cuts"))
 (gr_line (start 14 14)(end 0 14)(layer "Edge.Cuts"))
 (gr_line (start 0 14)(end 0 2)(layer "Edge.Cuts"))
 (gr_arc (start 0 2)(mid 0.585786 0.585786)(end 2 0)(layer "Edge.Cuts"))
 (footprint "part" (at 6 6 90)(property "Reference" "C1")
    (pad "1" smd rect (at 1 0 90)(size 2 1)(layers "F.Cu")(net "RST")))
 (segment (start 1 4)(end 11 4)(width 0.5)(layer "F.Cu")(net "RST"))
 (via (at 11 9)(size 0.6)(layers "F.Cu" "B.Cu")(net "GND"))
 (via (at 5 5)(size 0.8)(layers "F.Cu" "B.Cu")(net "GND"))
 (via (at 9 6)(size 0.8)(layers "F.Cu" "B.Cu")(net "RST")))"""


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "before.kicad_pcb"
    path.write_text(BOARD)
    return path


def goal(**changes):
    return OpenTask(
        **{
            "reference": "C1",
            "min_area_mm2": 12,
            "min_coverage": 60,
            "max_area_mm2": 52,
            "radius_mm": 6,
            **changes,
        }
    )


def edit(**changes):
    return Edit(
        **{
            "action": "local",
            "net": "GND",
            "layer": "B.Cu",
            "region": (3, 3, 8, 8),
            "clearance_mm": 0.273,
            **changes,
        }
    )


def piece(x, y, u, v, side="B.Cu"):
    return loads(
        f'(filled_polygon (layer "{side}")(pts (xy {x} {y})(xy {u} {y})(xy {u} {v})(xy {x} {v})))'
    )


def test_open_input_has_no_candidate_coordinates_or_labels(capsys):
    assert main(["bench", "list", "--suite", "open"]) == 0
    assert "op-04" in capsys.readouterr().out
    for case in load_open().cases:
        task = case.task()
        assert (
            not {"plans", "region", "solutions", "anchor", "clearances", "id"}
            & task.model_dump().keys()
        )
        assert task.reference in case.prompt()
        assert case.task(single=True).max_attempts == 1
    assert main(["bench", "list", "--suite", "open", "--case", "rz-02"]) == 2


def test_layout_probes_and_rounded_corner(source):
    root = read_board(source)
    geo = Layout(root)
    assert geo.info["nets"] == ["GND", "RST"]
    assert geo.locate("C1")["pads"][0]["at"] == (6, 5)
    assert geo.near((6, 6), "GND")["vias"][0]["at"] == (5, 5)
    assert geo.near((6, 6), radius=0.1)["count"] == 0
    assert not geo.outline.covers(Point(0.1, 0.1))
    window = geo.region([3, 3, 8, 8], 0.26)
    assert window["inside_edge_margin"]
    assert window["layers"]["F.Cu"]["blocked_estimate_mm2"] > 0
    assert window["layers"]["B.Cu"]["blocked_estimate_mm2"] == 0
    assert not geo.region([0.5, 0.5, 6, 6], 0.26)["inside_edge_margin"]
    with pytest.raises(ValueError):
        geo.near((0, 0), radius=55)
    with pytest.raises(ValueError):
        geo.region([0, 0, float("inf"), 3], 0.2)
    with pytest.raises(ValueError):
        geo.nearest((0, 0), "POWER")
    root.remove(children(root, "gr_line")[0])
    with pytest.raises(ValueError):
        perimeter(root)


@pytest.mark.parametrize(
    "changes",
    [
        {"min_area_mm2": 55},
        {"max_attempts": 5},
        {"reference": "../C1"},
        {"protect_net": "RST"},
        {"max_area_mm2": float("nan")},
        {"radius_mm": 2},
        {"min_clearance_mm": 0.1},
    ],
)
def test_invalid_goals(changes):
    with pytest.raises(ValueError):
        goal(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"net": "+3V3"},
        {"action": "cutout"},
        {"layer": "In1.Cu"},
        {"layer": "F.Cu"},
        {"clearance_mm": 0.199},
        {"clearance_mm": 0.2501},
        {"region": [4, 4, 5, 5]},
        {"region": [0.5, 0.5, 6, 6]},
        {"region": [3, 4, 11, 7]},
        {"region": [6, 4, 10, 9]},
        {"region": [1, 2, 10, 11]},
        {"region": [1, 2, 8, 8.0012]},
    ],
)
def test_scope_check_rejects_unsafe_proposals_before_write(source, changes):
    with pytest.raises(ValueError):
        goal(layer="B.Cu").validate_preview(edit(**changes), [], Layout(read_board(source)))
    assert list(source.parent.iterdir()) == [source]


def test_continuous_domain_and_repeat_guard(source):
    t = goal()
    geo = Layout(read_board(source))
    for i in range(41):
        plan = edit(region=[3, 3, 8 + i / 1000, 8], clearance_mm=(201 + i) / 1000)
        assert t.validate_preview(plan, [], geo) == ((5, 5), None)
    history = [{"plan": plan.model_dump(mode="json"), "grade": {"passed": False}}]
    with pytest.raises(ValueError, match="repeated"):
        t.validate_preview(plan, history, geo)
    history[0]["grade"]["passed"] = True
    assert t.budget(history) == 0


def test_only_connected_fill_counts_even_if_reported_total_is_large(source):
    target = source.with_name("after.kicad_pcb")
    p = edit()
    t = goal()
    assert grade_edit(source, source, p, t, CLEAN)["score"] == 0
    edit_board(source, target, p)
    root = read_board(target)
    z = select(root, p)
    z.extend([piece(3, 3, 5.1, 8), piece(5.2, 3, 8, 8)])
    target.write_text(dumps(root))
    measured = grade_edit(source, target, p, t, CLEAN)
    assert measured["connected_mm2"] == 10.5 and measured["coverage_pct"] == 42
    assert measured["score"] == 35 and not measured["passed"]
    # High density in a tiny window cannot satisfy the absolute area gate.
    t = goal(min_area_mm2=18, min_coverage=35)
    assert not grade_edit(source, target, p, t, CLEAN)["checks"]["connected_area"]
    z[-2:] = [piece(3, 3, 8, 8)]
    target.write_text(dumps(root))
    assert grade_edit(source, target, p, t, CLEAN)["passed"]
    assert grade_edit(source, target, p, t, {**CLEAN, "unconnected_items": [{}]})["score"] == 0
    protected = grade_edit(source, target, p, goal(protect_net="RST", gap_mm=0.7), CLEAN)
    assert protected["via_gap_mm"] == 0.6 and protected["score"] == 0
    child(z, "layer")[1] = "F.Cu"
    target.write_text(dumps(root))
    assert not grade_edit(source, target, p, t, CLEAN)["passed"]


def test_offline_planner_queries_through_mcp_and_replans(source, monkeypatch):
    choices = []

    def refill(path):
        root = read_board(path)
        z = child(root, "zone")
        side = child(z, "layer")[1]
        if len(choices) == 1:
            z.append(piece(4.5, 4.5, 5.5, 5.5, side))
        else:
            z.append(piece(*choices[-1].region, side))
        path.write_text(dumps(root))
        return CLEAN

    monkeypatch.setattr("copperloop.real.grading.refill", refill)

    def approve(p):
        choices.append(p)
        return True

    t = goal()
    result = asyncio.run(execute(source.parent, t.prompt(), t, spatial_policy(), approve))
    first, second = result["attempts"]
    assert first["grade"]["connected_mm2"] == 1
    assert second["grade"]["passed"] and choices[0].region != choices[1].region
    assert choices[0].layer == "B.Cu"
    trace = json.loads((source.parent / "trace.json").read_bytes())
    assert [r["tool"] for r in trace if "args" in r][:4] == [
        "inspect_pcb",
        "locate_component",
        "find_vias",
        "inspect_region",
    ]
    assert "plans" not in trace[1]["result"]["task"]
    assert source.read_text() == BOARD


def test_failure_keeps_tool_trace_without_private_text(source):
    def fail(messages, info):
        if len(messages) == 1:
            return ModelResponse(parts=[TextPart("private text"), ToolCallPart("inspect_pcb", {})])
        raise RuntimeError("private exception")

    with pytest.raises(RuntimeError):
        asyncio.run(
            execute(source.parent, "private input", goal(), FunctionModel(fail), lambda _: True)
        )
    trace = (source.parent / "trace.json").read_text()
    assert "inspect_pcb" in trace and "private" not in trace
    assert json.loads((source.parent / "partial.json").read_bytes())["attempts"] == []


@pytest.mark.parametrize("strategy", ["deepseek-initial", "deepseek-retry", "spatial"])
def test_published_open_records(strategy):
    report = json.loads((DOCS / f"{strategy}.json").read_bytes())
    suite = load_open()
    assert report["dataset"] == suite.version
    assert report["metrics"] == aggregate(report["cases"])
    for row in report["cases"]:
        case = suite.select([row["id"]])[0]
        assert case.objective.model_dump(mode="json") == row["objective"]
        if row["error"]:
            assert row["status"] == "error" and row["score"] == 0
            continue
        assert 1 <= len(row["attempts"]) <= row["budget"]
        for attempt in row["attempts"]:
            x, y, u, v = attempt["region"]
            assert (
                abs(attempt["coverage_pct"] - 100 * attempt["connected_mm2"] / ((u - x) * (v - y)))
                < 0.006
            )
            assert attempt["passed"] == (not attempt["failed_checks"])
        assert row["first_pass"] == row["attempts"][0]["passed"]


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not kicad("version", cwd=Path.cwd()).startswith("10.")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Needs KiCad 10 and a fetched STM32 board",
)
def test_real_open_plan_and_replay_reject_changed_measurements(tmp_path):
    dest = tmp_path / "run"
    assert (
        main(
            [
                "plan",
                "--project",
                "stm32",
                "--near",
                "C11",
                "--min-area",
                "48",
                "--max-area",
                "90",
                "--radius",
                "7",
                "--min-coverage",
                "85",
                "--out",
                str(dest),
            ]
        )
        == 0
    )
    output = next(dest.glob("*/op-custom/result.json"))
    assert json.loads(output.read_bytes())["after"]["connected_mm2"] >= 48
    assert "Via-connected copper" in output.with_name("report.html").read_text()
    archive = json.loads((DOCS / "deepseek-initial.json").read_bytes())
    archive["cases"][0]["attempts"][0]["coverage_pct"] = 12
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(archive))
    assert (
        main(
            [
                "bench",
                "verify",
                "--suite",
                "open",
                "--replay",
                str(changed),
                "--case",
                "op-01",
                "--out",
                str(tmp_path),
            ]
        )
        == 1
    )
