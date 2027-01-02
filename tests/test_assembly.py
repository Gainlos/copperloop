"""Offline procurement, artifact and netlist contract tests."""

import json

import pytest

from copperloop.assembly import catalogue as c
from copperloop.assembly import runner, verify
from copperloop.cli import main
from copperloop.functional.analysis import margins
from copperloop.functional.spec import TASKS


@pytest.mark.parametrize("task", TASKS.values(), ids=TASKS)
def test_export_and_two_joint_witnesses(task, tmp_path):
    project = tmp_path / "public"
    assert main(["assembly", "export", task.key, "--out", str(project)]) == 0
    assert (project / "CL.kicad_sym").is_file() and (project / "CL.pretty").is_dir()
    data = dict(verify._files(project))
    assert verify._values(task, data[verify.PCB], verify.linked_board) == task.initial
    assert verify._values(task, data[verify.SCH], verify.schematic) == task.initial
    assert c.parse_bom(data[verify.BOM], task).keys() == c.expected(task, task.initial).keys()
    info = json.loads((project / "requirements.json").read_bytes())
    assert info["purchase"]["units"] == 50
    assert "witness" not in str(info)
    choices = []
    for arm in ("joint", "alternate"):
        q, order = runner.design(task, arm)
        assert not c.violations(task, c.expected(task, q), order)["issues"]
        assert margins(task, [q])[1][0] >= 0
        choices.append(q)
    assert choices[0] != choices[1]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda b: b + b"J1,J-V-PORT\n", "duplicate"),
        (lambda b: b.replace(b"J2,J-V-PORT\n", b""), "references"),
        (lambda b: b.replace(b"J-V-PORT", b"invented"), "unknown_sku"),
        (lambda b: b.replace(b"reference", b"part"), "header"),
        (lambda b: b + b"\xff", "encoding"),
        (lambda b: b.replace(b"J1,J-V-PORT", b"J1,J-V-PORT,3"), "row"),
    ],
)
def test_bad_bom_rejected_preflight(change, reason, tmp_path):
    task = TASKS["F04"]
    runner.export(task, tmp_path / "input")
    path = tmp_path / "input" / verify.BOM
    path.write_bytes(change(path.read_bytes()))
    result = verify.verify(task, path.parent, tmp_path / "out")
    assert result["status"] == "invalid_artifact" and reason in result["reason"]


def test_stock_per_board_vs_whole_run_and_cost_limits():
    task = TASKS["F04"]
    q, order = runner.design(task, "unchanged")
    defects = c.violations(task, c.expected(task, q), order)
    assert [x["rule"] for x in defects["issues"]] == ["stock", "stock"]
    assert defects["issues"][0]["required"] == 100 and defects["issues"][0]["available"] == 80
    q, order = runner.design(task, "electrical_first")
    cost = c.violations(task, c.expected(task, q), order)
    assert cost["issues"] == [{"rule": "cost", "limit": 36}]
    assert cost["cents"] == 41 and cost["lot_cents"] == 2050
    q, order = runner.design(task, "joint")
    assert c.violations(task, c.expected(task, q), order)["cents"] == 35


def test_voltage_value_and_footprint_are_independent():
    task = TASKS["F03"]
    q, order = runner.design(task, "minimal")
    parts = c.expected(task, q)
    assert c.violations(task, parts, order)["issues"] == [{"rule": "rating", "ref": "C1"}]
    wrong = {**order, "C1": order["R1"]}
    assert {x["rule"] for x in c.violations(task, parts, wrong)["issues"]} >= {"footprint", "value"}


@pytest.mark.parametrize("filename", [verify.PCB, verify.SCH, verify.BOM])
def test_untrusted_files_cannot_redirect_extraction(filename, tmp_path):
    task = TASKS["F01"]
    project = tmp_path / "input"
    runner.export(task, project)
    p = project / filename
    copy = tmp_path / filename
    p.rename(copy)
    p.symlink_to(copy)
    assert verify.verify(task, project, tmp_path / "out")["status"] == "invalid_artifact"
    with pytest.raises(ValueError, match="outside"):
        verify.verify(task, project, project / "unsafe")


def test_protected_symbol_and_route(tmp_path):
    task = TASKS["F02"]
    for index, (filename, needle) in enumerate(
        [(verify.SCH, b"passive"), (verify.PCB, b"segment")]
    ):
        project = tmp_path / f"in-{index}"
        runner.export(task, project)
        p = project / filename
        p.write_bytes(p.read_bytes().replace(needle, b"deleted"))
        assert (
            verify.verify(task, project, tmp_path / f"out-{index}")["reason"] == "protected_content"
        )


def test_duplicate_pin_in_kiCad_xml(tmp_path):
    p = tmp_path / "net.xml"
    p.write_text(
        '<export><nets><net name="x"><node ref="J1" pin="1"/><node ref="J1" pin="1"/></net></nets></export>'
    )
    with pytest.raises(ValueError, match="Repeated schematic pin"):
        verify._netlist(p)
