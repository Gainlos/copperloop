"""Placement contracts, remeasured copper, coordinate search and replay."""

import json
import shutil
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from sexpdata import loads

from copperloop.board import child
from copperloop.cli import main
from copperloop.placement.board import (
    courtyard,
    footprint,
    move,
    pins,
    placement_checks,
    same_board,
)
from copperloop.placement.controller import feedback
from copperloop.placement.dataset import TASKS, Plan, Pose
from copperloop.placement.grade import grade, measure
from copperloop.placement.runner import aggregate, load_replay, replay
from copperloop.placement.search import plans
from copperloop.real.sources import DEFAULT_CACHE, SOURCES

DOCS = Path(__file__).parents[1] / "docs" / "placement"


@pytest.fixture
def evidence():
    return json.loads((DOCS / "summary.json").read_bytes())


@pytest.fixture
def board():
    root = loads("(kicad_pcb)")
    corners = [(30, 40), (80, 40), (80, 80), (30, 80), (30, 40)]
    for (x, y), (u, v) in zip(corners, corners[1:], strict=False):
        root.append(loads(f'(gr_line(start {x} {y})(end {u} {v})(layer "Edge.Cuts"))'))
    for name, x, y, number in [("C13", 58, 74, "1"), ("U2", 53, 69, "31")]:
        root.append(
            loads(f"""(footprint "rect"(layer "F.Cu")(at {x} {y})(uuid "{name}")
            (property "Reference" "{name}")
            (fp_line(start -1 -0.5)(end 1 -0.5)(layer "F.CrtYd"))
            (fp_line(start 1 -0.5)(end 1 0.5)(layer "F.CrtYd"))
            (fp_line(start 1 0.5)(end -1 0.5)(layer "F.CrtYd"))
            (fp_line(start -1 0.5)(end -1 -0.5)(layer "F.CrtYd"))
            (pad "{number}" smd rect(at 0.5 0)(size 0.4 0.6)(layers "F.Cu")(net "signal")))""")
        )
    return root


def proposal(x=53, y=71, angle=0):
    return Plan(placements=[Pose(ref="C13", x=x, y=y, angle=angle)])


def test_place_list_and_no_live_credentials_by_default(capsys):
    assert main(["place", "list", "--case", "P2"]) == 0
    out = capsys.readouterr().out
    assert "D4" in out and "P1" not in out
    for flags in (
        ["--mode", "agent"],
        ["--model", "custom"],
        ["--dsh"],
        ["--mode", "pack", "--live"],
    ):
        assert main(["place", "run", *flags]) == 2


@pytest.mark.parametrize(
    "changes", [{"ref": "../other"}, {"x": float("nan")}, {"y": 1.0000001}, {"angle": 45}, {"z": 1}]
)
def test_pose_is_bounded(changes):
    with pytest.raises(ValueError):
        Pose.model_validate({"ref": "C13", "x": 53, "y": 71, "angle": 0, **changes})


def test_move_requires_exact_movable_set(board):
    p = proposal().placements[0]
    for parts in [[p.model_copy(update={"ref": "U2"})], [p, p]]:
        with pytest.raises(ValueError, match="exactly once"):
            move(board, TASKS["P1"], Plan(placements=parts))
    with pytest.raises(ValueError):
        move(board, TASKS["P2"], proposal())


def test_move_sets_absolute_pad_angle_and_preserves_other_objects(board):
    task = TASKS["P1"]
    original = deepcopy(board)
    rotated = move(board, task, proposal(angle=90))
    assert pins(rotated)["C13.1"] == ((53, 70.5), "signal")
    assert courtyard(footprint(rotated, "C13")).bounds == (52.5, 70, 53.5, 72)
    again = move(rotated, task, proposal(angle=270))
    assert pins(again)["C13.1"][0] == (53, 71.5)
    assert child(child(footprint(again, "C13"), "pad"), "at")[3] == 270
    assert footprint(again, "U2") == footprint(board, "U2") and board == original
    assert same_board(move(again, task, proposal(58, 74)), original)


def test_whole_courtyard_window_edge_and_overlap(board):
    task = TASKS["P1"]

    def issues(x, y):
        return placement_checks(move(board, task, proposal(x, y)), task)

    assert issues(51.5, 72)["outside"] == ["C13"]
    assert issues(31.25, 72)["edge"] == ["C13"]
    assert issues(53, 69.75)["overlaps"] == [["C13", "U2"]]
    assert not issues(53, 70)["overlaps"]


@pytest.mark.parametrize("change", ["fixed", "pad", "uuid", "extra"])
def test_saved_tampering_aborts_routing(board, tmp_path, monkeypatch, change):
    def save(root, path, project=None):
        actual = deepcopy(root)
        if change == "fixed":
            child(footprint(actual, "U2"), "at")[1] += 1
        elif change == "pad":
            child(child(footprint(actual, "C13"), "pad"), "size")[1] = 0.1
        elif change == "uuid":
            child(footprint(actual, "C13"), "uuid")[1] = "changed"
        else:
            actual.append(loads('(segment(start 1 2)(end 2 3)(net "other"))'))
        return actual, {"violations": [], "unconnected_items": [{}]}

    monkeypatch.setattr("copperloop.placement.grade.save", save)
    record = measure(board, TASKS["P1"], proposal(), tmp_path, 1)
    assert not record["checks"]["preserved"] and not record["passed"]
    assert record["probe"] is None


def test_scoring_limits():
    ref = dict(span_total=2, probe={"total": 3}, passed=True)
    assert grade(ref, ref)["score"] == 100
    assert grade(dict(ref, span_total=4, probe={"total": 6}), ref)["score"] == 80
    assert grade(dict(ref, passed=False), ref)["score"] == 0


def test_calibration_and_physical_counterexample(evidence):
    rows, inputs = load_replay(DOCS / "summary.json")
    assert set(rows) == {"P1", "P2", "P3", "P4"} and all(
        set(m) == {"pack", "search", "agent"} for m in rows.values()
    )
    assert aggregate(evidence["cases"]) == evidence["metrics"]
    for item in inputs.values():
        assert item["reference"]["passed"]
        assert item["initial"]["legal"] and not item["initial"]["passed"]
        assert item["initial"]["opens"] == item["reference"]["opens"]
    counter = inputs["P4"]["skew"]
    assert [k for k, v in counter["checks"].items() if not v] == ["route_budget"]
    assert counter["probe"]["delta"] == 0.65 and counter["score"] == 0
    assert all(n["within_limit"] for n in counter["probe"]["nets"].values())
    assert inputs["P3"]["reference"]["opens"] - inputs["P3"]["reference"]["probe"]["opens"] == 4


@pytest.mark.parametrize("key", ["P1", "P2", "P3", "P4"])
def test_placers_only_need_public_geometry(evidence, key):
    view = evidence["inputs"][key]["observation"]
    assert not {"initial", "reference", "solutions", "placements"} & view.keys()
    for mode in ["pack", "search"]:
        predicted = plans(view, mode)
        measured = next(r for r in evidence["cases"] if r["case"] == key and r["mode"] == mode)
        assert predicted[0].model_dump(mode="json") == measured["attempts"][0]["plan"]
        for p in predicted:
            p.check(TASKS[key])


def test_traces_and_measurements_exclude_reference_feedback(evidence):
    for key, filename in [("P1", "capacitor-tools.json"), ("P4", "usb-tools.json")]:
        trace = json.loads((DOCS / filename).read_bytes())
        assert trace[1]["result"] == evidence["inputs"][key]["observation"]
        row = next(r for r in evidence["cases"] if r["case"] == key and r["mode"] == "agent")
        events = [e["result"] for e in trace if e["tool"] == "place_components" and "result" in e]
        for i, (event, a) in enumerate(zip(events, row["attempts"], strict=True)):
            assert event == feedback(a, 2 - i)
            assert "score" not in event and "reference" not in event


@pytest.mark.parametrize(
    "fault", ["dataset", "case", "mode", "duplicate", "budget", "fixed", "metrics"]
)
def test_replay_rejects_untrusted_input(evidence, tmp_path, fault):
    r = evidence["cases"][0]
    if fault == "dataset":
        evidence["dataset"] = "unknown"
    elif fault in ("case", "mode"):
        r[fault] = "../escape"
    elif fault == "duplicate":
        evidence["cases"][1] = r
    elif fault == "budget":
        r["attempts"] *= 4
    elif fault == "fixed":
        r["attempts"][0]["plan"]["placements"][0]["ref"] = "U2"
    else:
        evidence["metrics"]["agent"]["passed"] = 4
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError):
        load_replay(path)


def test_replay_detects_modified_probe_and_extra_submissions(evidence, tmp_path):
    row = next(r for r in evidence["cases"] if r["mode"] == "search")
    record = deepcopy(row["attempts"][0])
    problem = SimpleNamespace(task=TASKS[row["case"]], submit=lambda folder, plan: record)
    assert replay(problem, tmp_path, row)["match"]
    record["probe"]["total"] += 1
    assert not replay(problem, tmp_path, row)["match"]
    row["attempts"] *= 2
    with pytest.raises(ValueError, match="after passing"):
        replay(problem, tmp_path, row)


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_real_placement_probe_and_replay(tmp_path):
    args = ["--out", str(tmp_path)]
    assert main(["place", "run", "--case", "P4", "--mode", "search", *args]) == 0
    folder = next(tmp_path.iterdir())
    data = json.loads((folder / "summary.json").read_bytes())
    attempt = data["cases"][0]["attempts"][0]
    assert attempt["passed"] and attempt["probe"]["opens"] == attempt["opens"] - 2
    assert (folder / "P4/search/01/placed.kicad_pcb").exists()
    assert (folder / "P4/search/01/probe.drc.json").exists()
    assert "__PLACEMENT_DATA__" not in (folder / "index.html").read_text()
    assert main(["place", "replay", str(folder / "summary.json"), *args]) == 0
