"""Fresh KiCad and ngspice checks using the same interface as an external participant."""

import json
import shutil

import pytest

from copperloop.assembly.verify import PCB, SCH
from copperloop.design import audit, controls, grade, physical, render, solver
from copperloop.design.contract import TASKS

pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli")),
    reason="requires native design verification",
)


@pytest.fixture(scope="module")
def plan():
    return {(row["task"], row["arm"]): row for row in controls.plan()["trials"]}


@pytest.mark.parametrize(
    ("key", "arm"),
    [
        ("D01", "blank"),
        ("D01", "divider"),
        ("D01", "open"),
        ("D01", "short"),
        ("D01", "collision"),
        ("D02", "stock"),
        ("D03", "divider"),
        ("D03", "alternate"),
        ("D04", "joint"),
    ],
)
def test_blank_board_synthesis_and_isolated_faults(plan, key, arm, tmp_path):
    row = plan[key, arm]
    src = tmp_path / "design.json"
    src.write_text(json.dumps(row["design"]))
    r = grade.evaluate(TASKS[key], src, tmp_path / "evidence")
    record = audit._raw(tmp_path, row)
    point = audit._score(row, record)
    assert audit.matches(point) and point["status"] == r["status"]
    failed = {k for k, v in point["gates"].items() if v is False}
    if arm == "collision":
        assert failed == {"mechanical"}
    if arm == "stock":
        assert failed == {"procurement"} and r["physical"]["purchase"]["shortage"] == {"68n": 50}
    if arm == "short":
        assert set(r["physical"]["drc"]) & {"shorting_items", "clearance"}
    if arm == "open":
        assert r["physical"]["opens"]
    if arm == "joint":
        assert r["quality"]["components"] == 2
        (tmp_path / "evidence" / PCB).write_bytes(b"")
        with pytest.raises(ValueError, match="evidence_hashes"):
            audit._raw(tmp_path, row)


def test_native_changed_schematic_or_bom_prevents_delivery(plan, tmp_path):
    data = plan["D01", "joint"]["design"]
    render.create(TASKS["D01"], data, tmp_path)
    sheet = tmp_path / SCH
    content = sheet.read_text()
    assert content.count('"10k"') == 1
    sheet.write_text(content.replace('"10k"', '"22k"'))
    (tmp_path / "bom.csv").write_text("reference,stock_label\nR1,10k\n")
    physical.execute(tmp_path)
    native, task = physical.inspect(TASKS["D01"], data, tmp_path)
    gates = physical.gates(native)
    assert gates["drc"] and not gates["parity"] and not gates["netlist"]
    assert not gates["procurement"] and task is None


def test_layer_change_at_plated_pads_and_unseen_numbering(tmp_path):
    data = solver._layout(("RC",))
    data["bom"] = {"R1": "470R", "C1": "4.7u"}
    for k in ("netlist", "place", "bom"):
        data[k]["R88"] = data[k].pop("R1")
        data[k]["C76"] = data[k].pop("C1")
    for row in data["tracks"]:
        if row["net"] == "GND":
            row["layer"] = "B.Cu"
    src = tmp_path / "design.json"
    src.write_text(json.dumps(data))
    r = grade.evaluate(TASKS["D04"], src, tmp_path / "evidence")
    assert r["passed"] and r["gates"]["geometry"]


def test_saved_board_bytes_stable_on_repeated_export(plan, tmp_path):
    data = plan["D01", "joint"]["design"]
    boards = []
    for i in range(2):
        folder = tmp_path / str(i)
        folder.mkdir()
        render.create(TASKS["D01"], data, folder)
        physical.execute(folder)
        boards.append((folder / PCB).read_bytes())
    assert boards[0] == boards[1]


def test_native_supply_diagnostic_and_nearest_miss(tmp_path):
    from copperloop.stress import study, window
    from copperloop.stress.brief import STRESS

    for name, design in (
        (
            "joint",
            dict(
                solver._layout(("RC", "RC")),
                bom={"R1": "220R", "C1": "4.7u", "R2": "220R", "C2": "4.7u"},
            ),
        ),
        (
            "miss",
            study.nearest(
                3,
                dict(
                    netlist={"R1": ["VIN", "OUT"], "C2": ["OUT", "GND"], "C3": ["OUT", "GND"]},
                    bom={"R1": "330R", "C2": "4.7u", "C3": "4.7u"},
                ),
            ),
        ),
    ):
        src = tmp_path / (name + ".json")
        src.write_text(json.dumps(design))
        r = grade.evaluate(STRESS, src, tmp_path / name)
        assert r["passed"] is (name == "joint")
        assert r["gates"]["drc"] and r["gates"]["erc"]
        if r["passed"]:
            _, task = physical.inspect(STRESS, design, tmp_path / name)
            fine = window.run(task, tmp_path / "window")
            assert len(fine) == 17 and min(p["volts"] for p in fine.values()) > 4.75
        else:
            failed = {p["us"] for p in r["electrical"]["measurements"] if not p["passed"]}
            assert failed == {20}


@pytest.mark.parametrize("arm", ["retrace", "parallel"])
def test_native_copper_overlap_preserves_legal_parallel_route(plan, arm, tmp_path):
    from copperloop.suite.mutations import transform

    data = transform(plan["D01", "joint"]["design"], arm)
    src = tmp_path / "design.json"
    src.write_text(json.dumps(data))
    report = grade.evaluate(TASKS["D01"], src, tmp_path / "evidence")
    assert report["gates"]["drc"] and report["passed"] is (arm == "parallel")
    if arm == "retrace":
        assert not report["gates"]["geometry"] and report["electrical"] is None
        assert report["physical"]["geometry"]["repeated_mm"] == 5.08
