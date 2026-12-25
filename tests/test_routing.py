"""Routing tests include isolated geometry, a real MCP transport and pinned KiCad controls."""

import asyncio
import json
import shutil

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from sexpdata import loads

from copperloop.board import child, children, read_board
from copperloop.cli import main
from copperloop.real.sources import DEFAULT_CACHE, SOURCES
from copperloop.routing.agent import execute
from copperloop.routing.board import CASES, Route, Scene
from copperloop.routing.grade import Verifier, geometry, metrics
from copperloop.routing.runner import aggregate, load_replay, result
from copperloop.routing.search import Policy, solve

CLEAN = {"unconnected_items": [], "violations": []}
A = [41.5, 70, 0]
B = [43.5, 70, 0]


def fixture(tmp_path, level):
    c = CASES[level]
    centers = {
        "L1": [A, B],
        "L2": [[37, 56, 0], [49, 56, 0]],
        "L3": [[46, 43, 0], [48, 61, 0]],
        "L4": [[37, 58, 0], [45, 58, 0], [41, 61, 0]],
    }[level]
    text = '(kicad_pcb (layers (0 "F.Cu" signal)(2 "B.Cu" signal))'
    corners = [(30, 30), (70, 30), (70, 80), (30, 80), (30, 30)]
    for (x, y), (u, v) in zip(corners, corners[1:], strict=False):
        text += f'(gr_line(start {x} {y})(end {u} {v})(layer "Edge.Cuts"))'
    for i, (x, y, _) in enumerate(centers):
        text += f'(footprint "pad"(at {x} {y})(property "Reference" "P{i}")(pad "1" smd rect (at 0 0)(size 0.6 0.6)(layers "F.Cu")(net "{c.signal}")))'
    if level == "L2":
        text += '(segment(start 43 54)(end 43 58)(width 0.4)(layer "F.Cu")(net "OTHER"))'
    src = tmp_path / "input.kicad_pcb"
    src.write_text(text + ")")
    return src


def test_listing_is_offline_and_credentials_are_opt_in(capsys):
    assert main(["route", "list"]) == 0
    output = capsys.readouterr().out
    assert all(c.signal in output for c in CASES.values())
    assert main(["route", "run", "--dsh"]) == 2


@pytest.mark.parametrize("level", CASES)
def test_search_on_damaged_input_and_immutable_board(tmp_path, level):
    source = fixture(tmp_path, level)
    c = CASES[level]
    orig = source.read_bytes()
    scene = Scene(read_board(source), c)
    assert not {"paths", "reference", "score", "solutions"} & scene.describe().keys()
    route = solve(scene, Policy(order=list(scene.pins)))
    candidate = tmp_path / "after.kicad_pcb"
    route.write(source, candidate, c)
    assert orig == source.read_bytes()
    v = Verifier(source, candidate, c)
    clean = read_board(candidate)
    positive = v.grade(clean, CLEAN)
    assert positive["passed"] and positive["score"] == 100
    assert positive["metrics"]["via_count"] == (2 if level == "L3" else 0)
    assert positive["pin_pairs"] == ([3, 3] if level == "L4" else [1, 1])
    if level == "L2":
        assert positive["metrics"]["length_mm"] > 12
    broken = v.grade(read_board(source), CLEAN)
    assert not broken["checks"]["connected"] and broken["score"] == 0
    child(children(clean, "footprint")[0], "at")[1] += 1
    changed = v.grade(clean, CLEAN)
    assert not changed["checks"]["preserved"] and changed["score"] == 0


@pytest.mark.parametrize(
    "paths",
    [
        [],
        [[A]],
        [[A, A]],
        [[A, [41.7, 71, 1]]],
        [[A, [41.5, 70, 2]]],
        [[A, [float("nan"), 70, 0]]],
        [[A, [41.5000001, 70, 0]]],
        [[A, B] * 65],
    ],
)
def test_malformed_proposals(paths):
    with pytest.raises(ValueError):
        Route(paths=paths)


def test_restrict_window_layers_and_pin_order(tmp_path):
    c = CASES["L1"]
    source = fixture(tmp_path, "L1")
    scene = Scene(read_board(source), c)
    with pytest.raises(ValueError, match="each pin"):
        solve(scene, Policy(order=["P0.1", "P0.1"]))
    with pytest.raises(ValueError):
        scene.nearby(1, c.window)
    for p in ([41.5, 70, 1], [0, 0, 0]):
        with pytest.raises(ValueError, match="window"):
            Route(paths=[[A, p]]).write(source, tmp_path / "bad", c)
        assert not (tmp_path / "bad").exists()


def test_ki_errors_dangling_wrong_width_and_detour(tmp_path):
    c = CASES["L1"]
    source = fixture(tmp_path, "L1")
    board = tmp_path / "ref.kicad_pcb"
    Route(paths=[[A, B]]).write(source, board, c)
    v = Verifier(source, board, c)
    root = read_board(board)
    for typ, severity in (
        ("shorting_items", "error"),
        ("track_dangling", "warning"),
        ("clearance", "error"),
    ):
        g = v.grade(root, {**CLEAN, "violations": [{"severity": severity, "type": typ}]})
        assert g["checks"]["connected"] and not g["passed"] and g["score"] == 0 < g["diagnostic"]
    assert not v.grade(root, {**CLEAN, "unconnected_items": [{}]})["passed"]
    child(children(root, "segment")[0], "width")[1] = 0.1
    assert not v.grade(root, CLEAN)["checks"]["task_constraints"]
    for x, y, bends in ((42.5, 70, 0), (42.5, 71, 1)):
        path = tmp_path / f"{y}.kicad_pcb"
        Route(paths=[[A, [x, y, 0], B]]).write(source, path, c)
        g = v.grade(read_board(path), CLEAN)
        assert g["passed"] and g["metrics"]["bends"] == bends
        assert (g["score"] == 100) == (bends == 0)


def test_layers_do_not_connect_at_xy_and_barrier_cannot_be_ignored(tmp_path):
    c = CASES["L3"]
    source = fixture(tmp_path, "L3")
    path = tmp_path / "route.kicad_pcb"
    Route(
        paths=[[[46, 43, 0], [46, 49, 0], [46, 49, 1], [48, 57, 1], [48, 57, 0], [48, 61, 0]]]
    ).write(source, path, c)
    v = Verifier(source, path, c)
    root = read_board(path)
    assert v.grade(root, CLEAN)["passed"]
    root.remove(children(root, "via")[0])
    g = v.grade(root, CLEAN)
    assert not g["checks"]["connected"] and not g["checks"]["task_constraints"]
    direct = tmp_path / "front.kicad_pcb"
    Route(paths=[[[46, 43, 0], [48, 61, 0]]]).write(source, direct, c)
    g = v.grade(read_board(direct), CLEAN)
    assert g["checks"]["connected"] and not g["checks"]["task_constraints"]


def test_partial_tree_does_not_pass_and_other_copper_is_protected(tmp_path):
    c = CASES["L4"]
    source = fixture(tmp_path, "L4")
    path = tmp_path / "route.kicad_pcb"
    Route(paths=[[[37, 58, 0], [45, 58, 0]]]).write(source, path, c)
    root = read_board(path)
    v = Verifier(source, path, c)
    g = v.grade(root, CLEAN)
    assert g["pin_pairs"] == [1, 3] and g["score"] == 0
    root.append(loads('(segment(start 37 58)(end 41 61)(width 0.3)(layer "F.Cu")(net "OTHER"))'))
    assert not v.grade(root, CLEAN)["checks"]["preserved"]
    assert metrics(geometry(root, c))["length_mm"] == 8


def test_mcp_feedback_repair_and_worker_budget(tmp_path, monkeypatch):
    src = fixture(tmp_path, "L1")
    ref = tmp_path / "ref.kicad_pcb"
    Route(paths=[[A, B]]).write(src, ref, CASES["L1"])
    v = Verifier(src, ref, CASES["L1"])
    monkeypatch.setattr("copperloop.routing.grade.refill", lambda path: CLEAN)

    def agent(messages, info):
        replies = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        names = {t.name for t in info.function_tools}
        assert "route_astar" not in names
        if not replies:
            assert names == {"inspect_routing"}
            call = ToolCallPart("inspect_routing", {})
        elif len(replies) < 3:
            call = ToolCallPart("inspect_window", {"layer": 0, "window": [41, 69, 44, 71]})
        elif len(replies) == 3:
            assert names == {"submit_paths"}
            call = ToolCallPart("submit_paths", {"paths": [[A, [42, 70, 0]]]})
        elif len(replies) == 4:
            assert not replies[-1].content["passed"] and replies[-1].content["remaining"] == 2
            call = ToolCallPart("submit_paths", {"paths": [[A, B]]})
        else:
            assert not names
            call = TextPart("private model text")
        return ModelResponse(parts=[call])

    out = asyncio.run(execute(src, tmp_path, v, "direct", FunctionModel(agent)))
    assert out["error"] is None
    row = result("L1", "direct", out)
    assert row["passed"] and aggregate([row])["direct"]["recovered"] == 1
    assert len(children(read_board(tmp_path / "02" / "after.kicad_pcb"), "segment")) == 1
    assert "private model text" not in (tmp_path / "trace.json").read_text()
    failed = result("L1", "direct", dict(out, error="TimeoutError"))
    assert not failed["passed"] and failed["score"] == 0


def test_replay_rejects_untrusted_folder_names(tmp_path):
    fake = tmp_path / "fake.json"
    fake.write_text(
        json.dumps(
            {
                "dataset": "routing-0.5.0",
                "source": SOURCES["stm32"]["commit"],
                "cases": [{"level": "L1", "mode": "../escape", "attempts": [{}]}],
            }
        )
    )
    with pytest.raises(ValueError):
        load_replay(fake)


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Needs KiCad 10 and a fetched STM32 board",
)
def test_kicad_original_ablation_mcp_and_changed_replay(tmp_path):
    assert main(["route", "run", "--out", str(tmp_path)]) == 0
    root = next(tmp_path.iterdir())
    summary = json.loads((root / "summary.json").read_bytes())
    assert summary["metrics"]["astar"]["passed"] == 4
    assert summary["metrics"]["direct"]["passed"] == 1
    assert "__ROUTING_DATA__" not in (root / "index.html").read_text()
    for ctrl in summary["controls"].values():
        assert ctrl["broken"]["score"] == 0 and ctrl["reference"]["score"] == 100
    summary["cases"] = summary["cases"][:1]
    fake = tmp_path / "replay.json"
    args = ["route", "replay", str(fake), "--out", str(tmp_path)]
    fake.write_text(json.dumps(summary))
    assert main(args) == 0
    summary["cases"][0]["attempts"][0]["grade"]["metrics"]["length_mm"] += 1
    fake.write_text(json.dumps(summary))
    assert main(args) == 1


def test_saved_experiments_include_every_case_and_every_failure():
    from pathlib import Path

    docs = Path(__file__).parents[1] / "docs" / "routing"
    for name in ("offline", "deepseek", "initial"):
        path = docs / f"{name}.json"
        data = json.loads(path.read_bytes())
        assert data["metrics"] == aggregate(data["cases"])
        assert len(data["cases"]) == 8
        if name == "initial":
            assert data["metrics"]["direct"]["errors"] == 2
            with pytest.raises(ValueError):
                load_replay(path)
        else:
            assert len(load_replay(path)) == 8
            assert data["metrics"]["astar"]["passed"] == 4
            assert data["metrics"]["direct"]["passed"] == 1


def test_stable_identity_and_rejected_path_replay(tmp_path, monkeypatch):
    from copperloop.routing.agent import attempt
    from copperloop.routing.runner import replay

    c = CASES["L1"]
    source = fixture(tmp_path, "L1")
    path = tmp_path / "ref.kicad_pcb"
    Route(paths=[[A, B]]).write(source, path, c)
    verifier = Verifier(source, path, c)
    monkeypatch.setattr("copperloop.routing.grade.refill", lambda path: CLEAN)
    folder = tmp_path / "trial"
    folder.mkdir()
    bad = attempt(source, folder, verifier, {"paths": [[A, [0, 0, 0]]]})
    assert "rejected" in bad and not (folder / "after.kicad_pcb").exists()
    good = attempt(source, folder, verifier, {"paths": [[A, B]]})
    assert (folder / "after.kicad_pcb").read_bytes() == path.read_bytes()
    row = result("L1", "direct", dict(attempts=[bad, good], error=None))
    row["stable_ids"] = True
    assert replay(row, source, tmp_path, verifier)["match"]
