"""Analytic geometry, host-side checks, the frozen comparison and physical replay."""

import asyncio
import json
import shutil
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from sexpdata import dumps, loads
from shapely import LineString, box, union_all

from copperloop.board import child, children, read_board
from copperloop.cli import arguments, main
from copperloop.return_path import agent, study
from copperloop.return_path.audit import audit
from copperloop.return_path.fixtures import (
    CASES,
    ENDS,
    MAX_ATTEMPTS,
    PROTOCOL,
    controls,
    export,
    submit,
)
from copperloop.return_path.geometry import evaluate, ground
from copperloop.return_path.report import render
from copperloop.return_path.transfer import render as transfer_render
from copperloop.return_path.verifier import grade, reconstruct, shape_ok

DOC = Path(__file__).resolve().parents[1] / "docs/return-path"
PHYSICAL = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="requires KiCad 10 CLI")


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def test_true_gap_length_including_a_vertex_and_subgrid_slit():
    path = LineString([(104, 95), (120, 95), (120, 99), (144, 99)])
    plane = box(100, 80, 148, 110).difference(
        union_all([box(119, 94, 121, 97), box(134, 98, 134.01, 100)])
    )
    result = evaluate(path, plane)["projection"]
    assert result["longest_mm"] == 3
    assert result["missing_mm"] == 3.01
    assert result["gaps"][0] == dict(
        start_mm=15, end_mm=18, length_mm=3, points=[[119, 95], [120, 95], [120, 97]]
    )
    assert result["gaps"][1]["length_mm"] == 0.01


def test_disconnected_ground_and_an_island_cannot_cover_the_route():
    path = LineString(ENDS)
    left, right = box(100, 80, 116, 110), box(130, 80, 148, 110)
    result = evaluate(path, union_all([left, right]))
    assert not result["common_reference"]
    assert result["projection"]["missing_mm"] == 40
    island = box(119, 94, 129, 96)
    main = box(100, 80, 148, 110).difference(box(118, 88, 130, 101))
    result = evaluate(path, union_all([island, main]))
    assert result["isolated_mm"] == 10
    assert result["projection"]["missing_mm"] == 12
    assert result["corridor"]["missing_mm"] == 13


def test_clear_projection_is_not_enough_for_the_margin():
    path = LineString(ENDS)
    close = evaluate(path, box(100, 94.75, 148, 110))
    assert close["projection"]["covered_pct"] == 100
    assert close["corridor"]["missing_mm"] == 40
    assert close["edge_distance_mm"] == 0.25
    assert evaluate(path, box(100, 94.5, 148, 110))["corridor"]["missing_mm"] == 0


def test_ground_ignores_zone_outlines_other_layers_and_other_nets():
    root = loads("""(kicad_pcb
       (zone (net "GND") (layer "B.Cu")
        (polygon (pts (xy 0 0)(xy 6 0)(xy 6 5)(xy 0 5)))
        (filled_polygon (layer "B.Cu") (pts (xy 0 0)(xy 2 0)(xy 2 1)(xy 0 1)))
        (filled_polygon (layer "F.Cu") (pts (xy 0 0)(xy 6 0)(xy 6 5)(xy 0 5))))
       (zone (net "VCC") (layer "B.Cu")
        (filled_polygon (layer "B.Cu") (pts (xy 0 0)(xy 6 0)(xy 6 5)(xy 0 5)))))""")
    assert ground(root).equals(box(0, 0, 2, 1))


def test_order_independent_connection_rejects_extra_copper():
    a, b = ENDS
    p = (110, 95)
    valid = [(b, p), (p, a)]
    assert reconstruct(valid).length == 40
    for extra in [[(p, (110, 96))], [(a, p)], [((120, 90), (121, 90))]]:
        assert not reconstruct(valid + extra)
    assert not reconstruct([(a, (140, 90)), ((140, 90), (105, 90)), ((105, 90), b)])
    assert not shape_ok(LineString([a, (109, 92), b]))
    assert not shape_ok(LineString([a, (104, 84), (144, 84), b]))


def test_archive_matches_frozen_plan_and_scores(tmp_path):
    data, plan = saved("summary"), saved("plan")
    stats = audit(data)
    assert stats == saved("statistics")
    assert data["protocol"] == plan["protocol"] == PROTOCOL
    assert data["model"] == plan["model"]
    assert plan["prompt"] == agent.INSTRUCTIONS
    assert plan["max_submissions"] == MAX_ATTEMPTS
    assert list(data["cases"]) == list(plan["cases"]) == list(CASES)
    assert {k: c["observation"] for k, c in data["cases"].items()} == plan["cases"]
    assert plan["controls"] == {k: [list(p) for p in pts] for k, pts in controls()}
    for name, digest in plan["source"].items():
        assert (
            sha256(
                Path(study.__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
            == digest
        )
    assert stats["controls"] == dict(n=16, passed=8, drc_clean=16, unreferenced=7, margin_only=1)
    assert stats["agent"]["first"] == stats["agent"]["final"] == 8
    for k, c in data["cases"].items():
        a, b = c["controls"].values()
        assert a["metrics"]["length_mm"] == b["metrics"]["length_mm"]
        assert len(a["points"]) == len(b["points"])
        if k == "R06":
            assert a["passed"] and b["passed"]
        elif k == "R08":
            assert not a["passed"] and not b["passed"]
        else:
            assert a["passed"] != b["passed"]
    assert data["cases"]["R05"]["controls"]["north"]["metrics"]["isolated_mm"] == 10
    render(tmp_path, data, stats)
    assert "__REPORT_DATA__" not in (tmp_path / "index.html").read_text()


@pytest.mark.parametrize(
    "change",
    ["verdict", "points", "fill", "geometry", "stop", "observation", "terminal", "control"],
)
def test_rejects_changed_archive(change):
    data = saved("summary")
    c = data["cases"]["R01"]
    t = c["attempts"][0]
    if change == "verdict":
        t["passed"] = False
    elif change == "points":
        t["points"][1][0] += 1
    elif change == "fill":
        c["plane"] = []
    elif change == "geometry":
        t["metrics"]["edge_distance_mm"] = 10
    elif change == "stop":
        c["attempts"].append(deepcopy(t))
    elif change == "observation":
        c["observation"]["required_radius_mm"] = 0
    elif change == "terminal":
        t["proposed"][0][0] += 2
    elif change == "control":
        c["controls"]["south"] = c["controls"]["north"]
    with pytest.raises(ValueError):
        audit(data)


def test_no_key_required_for_replay_and_failed_sessions_preserved():
    args = arguments(["return-path", "replay", "example.json"])
    assert args.summary == Path("example.json")
    d = saved("summary")
    case = d["cases"]["R08"]
    case.update(attempts=[], failure="TimeoutError")
    stats = audit(d)
    assert stats["agent"]["cases"] == 8
    assert stats["agent"]["failures"] == 1 and stats["agent"]["final"] == 7


def test_real_board_diagnostic_is_separate_from_old_grade(tmp_path):
    real = saved("transfer")
    archive = json.loads((DOC.parent / "eco/transverse/summary.json").read_bytes())
    assert set(real["cases"]) == set(archive["cases"])
    assert real["before"]["/OPTO_A"]["gap_mm"] == 0.0005
    for k, groups in real["cases"].items():
        assert sorted(i for g in groups for i in g["indices"]) == list(range(1, 20))
        for g in groups:
            for i in g["indices"]:
                t = archive["cases"][k]["rows"][2 * i - 1]["attempts"][-1]
                assert t["proposal"] == g["proposal"] and t["grade"]["score"] == g["score"]
            for s in g["signals"].values():
                assert sum(LineString(p).length for p in s["gaps"]) == pytest.approx(
                    s["gap_mm"], abs=0.000003
                )
            assert g["signals"]["/K7R"]["gap_mm"] == 0
    assert real["cases"]["E14-48-BX"][0]["signals"]["/OPTO_A"]["gap_mm"] == 1.127748
    transfer_render(tmp_path, real)
    assert "__TRANSFER__" not in (tmp_path / "index.html").read_text()


@PHYSICAL
def test_fresh_grade_does_not_trust_cache_or_plane_edits(tmp_path):
    before = export(CASES["R01"], tmp_path)
    path = tmp_path / "signal.kicad_pcb"
    submit(before, path, next(controls())[1])
    original = path.read_bytes()
    t = grade(before, path, tmp_path / "normal")
    assert path.read_bytes() == original
    assert t["errors"] == t["opens"] == 0 and not t["passed"]
    root = read_board(path)
    zone = child(root, "zone")
    for cache in children(zone, "filled_polygon"):
        zone.remove(cache)
    path.write_text(dumps(root))
    assert grade(before, path, tmp_path / "clean") == t
    zone.remove(children(zone, "polygon")[-1])
    path.write_text(dumps(root))
    with pytest.raises(ValueError, match="Only CLK"):
        grade(before, path, tmp_path / "tampered")


@PHYSICAL
def test_feedback_and_budget_are_live_without_a_network(monkeypatch, tmp_path):
    decisions = []

    async def fake(model, board, history):
        decisions.append(len(history))
        if history:
            assert history[-1]["metrics"]["projection"]["missing_mm"] == 6
        return [list(p) for p in next(controls())[1]], dict(
            requests=1, input_tokens=8, output_tokens=4, elapsed_s=0.1
        )

    monkeypatch.setattr(study, "propose", fake)
    d = asyncio.run(study.run(tmp_path, ["R01"], object(), "mock"))
    assert decisions == list(range(MAX_ATTEMPTS))
    assert audit(d)["agent"]["final"] == 0


@PHYSICAL
def test_board_submission_across_independent_exports(tmp_path):
    before = export(CASES["R01"], tmp_path / "source")
    for arm, points in controls():
        path = tmp_path / f"{arm}.kicad_pcb"
        submit(before, path, points)
        saved_bytes = path.read_bytes()
        args = [
            "return-path",
            "grade",
            "--case",
            "R01",
            "--board",
            str(path),
            "--out",
            str(tmp_path / arm),
        ]
        assert main(args) == (1 if arm == "north" else 0)
        assert path.read_bytes() == saved_bytes
        result = json.loads(next((tmp_path / arm).glob("bench-*/grade.json")).read_bytes())
        assert result["checks"]["preserved"] and result["checks"]["drc"]
        assert result["metrics"]["projection"]["missing_mm"] == (6 if arm == "north" else 0)

    for old, new in [
        ('(property "Value" ""', '(property "Value" "edited"'),
        ("(at 104 95)", "(at 105 95)"),
        ('(net "GND")', '(net "CLK")'),
    ]:
        edited = saved_bytes.decode().replace(old, new, 1)
        assert edited != saved_bytes.decode()
        path.write_text(edited)
        assert main(args) == 2
    path.write_text("(kicad_pcb")
    assert main(args) == 2
