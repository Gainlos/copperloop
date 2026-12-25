"""Multi-net controls, board integrity, selective transitions and strict order replay."""

import asyncio
import json
import shutil
from copy import deepcopy
from itertools import permutations
from pathlib import Path

import pytest
from sexpdata import loads

from copperloop.board import child, children, read_board
from copperloop.cli import main
from copperloop.competition.controller import execute
from copperloop.competition.engine import GROUPS, Group, Router, validate_order
from copperloop.competition.runner import MODES, aggregate, load_replay, replay, result
from copperloop.competition.verifier import Verifier
from copperloop.real.sources import DEFAULT_CACHE, SOURCES
from copperloop.routing.board import Route

CLEAN = {"violations": [], "unconnected_items": []}
DOCS = Path(__file__).parents[1] / "docs" / "competition"
TARGETS = ("SWCLK", "SWDIO", "SWO")
TEST = Group("test", TARGETS, (2, 2, 14, 12), ())
NETS = {n: [[[3, 3 + 3 * i, 0], [13, 3 + 3 * i, 0]]] for i, n in enumerate(TARGETS)}


def source(tmp_path, paths=None):
    data = '(kicad_pcb(layers(0 "F.Cu" signal)(2 "B.Cu" signal))'
    corners = [(1, 1), (90, 1), (90, 80), (1, 80), (1, 1)]
    for (a, b), (c, d) in zip(corners, corners[1:], strict=False):
        data += f'(gr_line(start {a} {b})(end {c} {d})(layer "Edge.Cuts"))'
    for i, (n, path) in enumerate((paths or NETS).items()):
        for j, (x, y, _) in enumerate(path[0]):
            data += f'(footprint "test"(at {x} {y})(property "Reference" "P{i}_{j}")(pad "1" smd rect(at 0 0)(size 0.4 0.4)(layers "F.Cu")(net "{n}")))'
    path = tmp_path / "board.kicad_pcb"
    path.write_text(data + ")")
    return path


@pytest.fixture
def sample(tmp_path):
    path = source(tmp_path)
    ref = read_board(path)
    for name, points in NETS.items():
        Route(paths=points).append_to(ref, TEST.case(name))
    return Verifier(path, TEST, ref), ref


def test_compete_list_and_explicit_live_gate(capsys):
    assert main(["compete", "list"]) == 0
    assert "M5" in capsys.readouterr().out
    for option in (
        ["--mode", "agent"],
        ["--dsh"],
        ["--model", "local"],
        ["--live", "--mode", "fixed"],
    ):
        assert main(["compete", "run", *option]) == 2


@pytest.mark.parametrize(
    "order", [[], ["SWO"], ["SWO", "SWO", "SWCLK", "SWDIO"], [*TARGETS, "GND"]]
)
def test_only_valid_orders(order):
    with pytest.raises(ValueError):
        validate_order(TARGETS, order, {})


def test_stateful_route_preserves_unselected_copper_and_enforces_limits(sample):
    v, _ = sample
    router = Router(v.base, TEST)
    assert not {"orders", "reference", "solutions"} & router.describe().keys()
    first = router.submit(list(TARGETS))
    assert not first["conflicts"]
    second = router.submit(["SWCLK"])
    assert second["ripped"] == ["SWCLK"] and second["kept"] == ["SWDIO", "SWO"]
    for name in second["kept"]:
        assert first["paths"][name] == second["paths"][name]
    with pytest.raises(ValueError, match="Change"):
        router.submit(["SWCLK"])
    router.submit(["SWO"])
    with pytest.raises(ValueError, match="budget"):
        router.submit(["SWDIO"])


def test_host_rejects_tampered_retained_copper(sample, tmp_path):
    v, _ = sample
    r = Router(v.base, TEST)
    a = r.submit(list(TARGETS))
    b = r.submit(["SWO"])
    b["paths"]["SWCLK"][0][1][1] += 0.1
    with pytest.raises(ValueError, match="transition"):
        v.measure(tmp_path / "bad", b, a["paths"])
    assert not (tmp_path / "bad").exists()


def test_inter_net_short_fails_despite_full_connectivity(sample):
    v, ref = sample
    assert v.grade(ref, CLEAN)["score"] == 100
    ref.append(loads('(segment(start 8 3)(end 8 6)(width 0.3)(layer "F.Cu")(net "SWCLK"))'))
    grade = v.grade(ref, CLEAN)
    assert grade["connected"] == 3 and grade["checks"]["preserved"]
    assert not grade["checks"]["design_rules"] and grade["score"] == 0
    assert not grade["nets"]["SWDIO"]["clearance"]


def test_extra_keepout_and_fixed_design_are_independent(sample):
    v, ref = sample
    constrained = Group("test", TARGETS, TEST.window, ((7, 2, 8, 4),))
    other = Verifier(v.source, constrained, ref)
    assert not other.grade(ref, CLEAN)["checks"]["design_rules"]
    child(children(ref, "footprint")[0], "at")[1] += 1
    altered = v.grade(ref, CLEAN)
    assert not altered["checks"]["preserved"] and not altered["passed"]


def test_no_credit_for_partial_routes_or_false_success(sample):
    v, ref = sample
    ref.remove(children(ref, "segment")[0])
    g = v.grade(ref, CLEAN)
    assert g["connected"] == 2 and g["score"] == 0 and g["diagnostic"] > 0
    assert not v.grade(v.base, CLEAN)["passed"]


def test_order_replay_rejects_modified_score_or_geometry(sample, tmp_path, monkeypatch):
    v, _ = sample
    monkeypatch.setattr("copperloop.competition.verifier.refill", lambda path: CLEAN)
    rec = v.measure(tmp_path / "first", Router(v.base, TEST).submit(list(TARGETS)), {})
    original = result(TEST, "fixed", [rec])
    assert replay(tmp_path / "ok", v, original)["match"]
    altered = deepcopy(original)
    altered["attempts"][0]["paths"]["SWO"][0][0][0] = 12
    assert not replay(tmp_path / "changed", v, altered)["match"]
    original["score"] = 11
    assert not replay(tmp_path / "score", v, original)["match"]


def test_mcp_planner_never_sees_calibration_or_original(tmp_path, monkeypatch):
    g = GROUPS["M1"]
    paths = {
        "SWCLK": [[[63.52, 42.95, 0], [53.75, 57.075, 0]]],
        "SWO": [[[62.25, 42.95, 0], [50.75, 57.075, 0]]],
    }
    path = source(tmp_path, paths)
    ref = read_board(path)
    for n, points in paths.items():
        Route(paths=points).append_to(ref, g.case(n))
    v = Verifier(path, g, ref)
    monkeypatch.setattr("copperloop.competition.verifier.refill", lambda path: CLEAN)
    attempts, error, usage = asyncio.run(execute(tmp_path, v, "fixed"))
    assert not error and len(attempts) == 1 and usage["tool_calls"] == 2
    trace = json.loads((tmp_path / "trace.json").read_bytes())
    assert trace[0]["tool"] == "inspect_networks" and trace[2]["tool"] == "route_networks"
    assert not {"controls", "paths", "calibration", "reference"} & trace[1]["result"].keys()


def test_exhaustive_evidence_and_post_repair_metrics():
    path = DOCS / "summary.json"
    data = json.loads(path.read_bytes())
    assert aggregate(data["cases"]) == data["metrics"]
    assert len(load_replay(path)) == len(GROUPS) * len(MODES)
    for key, group in GROUPS.items():
        rows = data["calibration"][key]["orders"]
        assert {tuple(r["order"]) for r in rows} == set(permutations(group.signals))
        assert 0 < sum(r["passed"] for r in rows) < len(rows)
        assert all(r["unconnected"] == len(r["blocked"]) and not r["errors"] for r in rows)
    assert data["metrics"]["selective"]["ripups"] < data["metrics"]["promote"]["ripups"]
    for row in data["cases"]:
        if row["mode"] in ("fixed", "longest"):
            assert len(row["attempts"]) == 1
        for prev, current in zip(row["attempts"], row["attempts"][1:], strict=False):
            for n in current["kept"]:
                assert current["grade"]["nets"][n] == prev["grade"]["nets"][n]


@pytest.mark.parametrize("fault", ["case", "mode", "duplicate", "unknown", "budget"])
def test_untrusted_replay_keys_and_budgets(tmp_path, fault):
    data = json.loads((DOCS / "summary.json").read_bytes())
    row = data["cases"][0]
    if fault in ("case", "mode"):
        row[fault] = "../escape"
    elif fault == "unknown":
        data["source"] = "unknown"
    elif fault == "duplicate":
        data["cases"][1] = row
    else:
        row["attempts"] *= 5
    path = tmp_path / "replay.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_replay(path)


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_kicad_selective_repair_and_replay(tmp_path):
    assert (
        main(["compete", "run", "--mode", "selective", "--case", "M5", "--out", str(tmp_path)]) == 0
    )
    root = next(tmp_path.iterdir())
    row = json.loads((root / "summary.json").read_bytes())["cases"][0]
    first, last = row["attempts"]
    assert first["conflicts"] == {"USB_D-": ["USB_D+"]}
    assert last["kept"] == ["SWCLK", "SWDIO"] and last["ripped"] == ["USB_D+"]
    assert row["passed"] and last["grade"]["errors"] == 0 and not first["grade"]["passed"]
    assert "__COMPETITION_DATA__" not in (root / "index.html").read_text()
    assert main(["compete", "replay", str(root / "summary.json"), "--out", str(tmp_path)]) == 0
