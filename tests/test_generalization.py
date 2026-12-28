"""Board split, projections, measurements and archived multi-board trial evidence."""

import hashlib
import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.board import child, children
from copperloop.cli import main
from copperloop.placement.board import courtyard, footprint, prepare_board
from copperloop.placement.fixtures import CIRCUITS, HOLDOUT
from copperloop.placement.generalization import ARCHIVE, recipes
from copperloop.placement.memory import source_task
from copperloop.placement.runner import Problem
from copperloop.placement.study_stats import analyze
from copperloop.placement.study_verify import validate
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES, SOURCES

DOCS = Path(__file__).resolve().parents[1] / "docs"
ARCHIVED = DOCS / "generalization"


def read(name):
    return json.loads((ARCHIVED / name).read_bytes())


def test_source_is_frozen_disjoint_and_contains_no_coordinates():
    blob = (DOCS / "adaptive/summary.json").read_bytes()
    assert hashlib.sha256(blob).hexdigest() == ARCHIVE
    old = json.loads(blob)
    assert old["protocol"]["source"] == SOURCES["stm32"]["commit"]
    projects = [SOURCES["stm32"], PLACEMENT_SOURCES["rp2040"], PLACEMENT_SOURCES["orbit"]]
    assert len({p["repo"] for p in projects}) == 3
    assert (
        len({d for p in projects for f, d in p["files"].items() if f.endswith(".kicad_pcb")}) == 3
    )
    cold = {(r["case"], r["repeat"]): r for r in old["trials"] if r["mode"] == "agent_cold"}
    for task in HOLDOUT.values():
        assert sorted(sum(CIRCUITS[task.board].values(), [])) == sorted(task.refs)
        assert source_task(task).profile != task.profile
        assert len(recipes(task)) == 4
        for recipe in recipes(task):
            r = cold[recipe["case"], recipe["repeat"]]
            decision = r["attempts"][0]["decision"]
            assert decision["method"] == "global"
            keys = ("objective", "compact", "separate", "spread")
            assert recipe["goal"] == {k: decision["goal"][k] for k in keys}


def test_preview_includes_all_boards_and_rejects_mixed_history(capsys):
    args = ["place", "study", "--cross-board"]
    assert main(args) == 0
    preview = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert preview == read("protocol.json")
    assert main([*args, "--case", "P10"]) != 0
    assert main(["place", "study", "--history", "missing", "--case", "X1"]) != 0
    assert main([*args, "--repeats", "6"]) != 0
    assert main([*args, "--case", "X3"]) == 0
    plan = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert list(plan["split"]["boards"]) == ["orbit"]


def test_cross_board_rates_and_costs_reproduce():
    data = read("summary.json")
    assert data["protocol"] == read("protocol.json")
    stats = analyze(data)
    assert stats == read("statistics.json")
    for board in ("rp2040", "orbit"):
        group = stats["groups"][board]
        assert group["tasks"] == [k for k, t in HOLDOUT.items() if t.board == board]
        assert all(policy["n"] == 8 for policy in group["modes"].values())
    assert sum(p["searches"] for p in stats["projection"].values()) == 16
    assert sum(p["measured"] for p in stats["projection"].values()) == 12
    for mode, row in stats["groups"]["all"]["modes"].items():
        assert row["passed"] == sum(
            stats["groups"][b]["modes"][mode]["passed"] for b in ("rp2040", "orbit")
        )


@pytest.mark.parametrize(
    "field", ["board", "recipe", "score", "pose", "source", "observation", "case"]
)
def test_cross_board_mixups_are_rejected(field):
    data = read("summary.json")
    plan = data["protocol"]["split"]
    item = data["inputs"]["X1"]
    if field == "board":
        plan["boards"]["orbit"] = deepcopy(plan["boards"]["rp2040"])
    elif field == "recipe":
        plan["briefs"]["X1"]["recipes"][0]["goal"]["first"] = ["R6"]
    elif field == "score":
        data["trials"][0]["attempts"][0]["score"] += 1
    elif field == "pose":
        item["history"]["audit"][0]["seed"]["plan"]["placements"][0]["x"] += 1
    elif field == "source":
        item["history"]["source"] = "X2"
    elif field == "observation":
        item["observation"]["trade"]["zero_full"]["area"][0] += 1
    else:
        data["protocol"]["tasks"][0] = "P10"
    with pytest.raises(ValueError):
        validate(data)


@pytest.mark.parametrize("key", ["X1", "X3"])
def test_engineering_controls_with_real_project_rules(key, tmp_path):
    task = HOLDOUT[key]
    source = PLACEMENT_SOURCES[task.board]
    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / task.board / source["commit"]).exists()
    ):
        pytest.skip("Requires pinned board and KiCad CLI")
    root, opens = prepare_board(tmp_path, DEFAULT_CACHE, task.board)
    problem = Problem(tmp_path, task, root, opens)
    assert problem.reference["trade"]["feasible"]
    assert problem.start["legal"] and not problem.start["passed"]
    assert problem.evidence()["observation"] == read("summary.json")["inputs"][key]["observation"]
    for name in ("input/placed", "reference/probe", "unrouted"):
        assert (tmp_path / (name + ".kicad_pro")).read_bytes() == (
            tmp_path / "before.kicad_pro"
        ).read_bytes()
    if key == "X1":
        r = footprint(root, "R1")
        assert any(child(rect, "layer")[1] == "F.CrtYd" for rect in children(r, "fp_rect"))
        assert courtyard(r).area == pytest.approx(1.86 * 0.94)
