"""Native KiCad cross-checks of assembled deliverables in a clean directory."""

import shutil

import pytest

from copperloop.assembly import catalogue, runner, verify
from copperloop.functional.grade import engines
from copperloop.functional.spec import TASKS

pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli")),
    reason="requires the pinned physical job",
)


@pytest.fixture(scope="module")
def native():
    return engines()


@pytest.mark.parametrize("task", TASKS.values(), ids=TASKS)
def test_native_delivery_every_gate_and_rebuilt_libraries(task, tmp_path, native):
    public = tmp_path / "public"
    runner.submit(task, public, *runner.design(task, "joint"))
    (public / "fp-lib-table").write_text("not a library")
    (public / "submission.kicad_pro").write_text("not project settings")
    (public / "net.xml").write_text("not a netlist")
    result = verify.verify(task, public, tmp_path / "verified", versions=native)
    assert result["status"] == "pass" and all(result["gates"].values())
    assert len(result["gates"]) == 6
    assert result["electrical"]["passed"] and not result["purchase"]["issues"]
    assert result["erc"] == result["parity"] == {}
    assert not result["mismatched_pins"] and not result["mismatched_references"]


def test_native_saved_board_passes_but_schematic_disagrees(tmp_path, native):
    task = TASKS["F02"]
    public = tmp_path / "public"
    q, order = runner.design(task, "joint")
    runner.submit(task, public, q, order)
    (public / verify.SCH).write_bytes(verify.schematic(task, {**q, "C1": task.initial["C1"]}))
    r = verify.verify(task, public, tmp_path / "verified", versions=native)
    assert r["status"] == "delivery_failure" and r["passed"] is False
    assert r["gates"] == dict(
        erc=True, drc=True, parity=False, netlist=False, bom=True, behavior=True
    )
    assert r["mismatched_references"] == ["C1"] and r["parity"]


def test_native_bom_only_failure_does_not_erase_measured_behavior(tmp_path, native):
    task = TASKS["F04"]
    public = tmp_path / "public"
    runner.submit(task, public, *runner.design(task, "electrical_first"))
    r = verify.verify(task, public, tmp_path / "verified", versions=native)
    assert r["gates"] == dict(
        erc=True, drc=True, parity=True, netlist=True, bom=False, behavior=True
    )
    assert r["purchase"]["issues"] == [{"rule": "cost", "limit": catalogue.LIMITS["F04"]}]
    assert r["electrical"]["passed"] and not r["passed"]
