"""A real saved four-file product. Never ship the blind vault to CI."""

import shutil
from pathlib import Path

import pytest

from copperloop.blind import baselines, kit, vault
from copperloop.blind.grade import grade
from copperloop.blind.workorder import DEV, canonical, parse

pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli")),
    reason="requires native three-port verification",
)
DEMO = Path(__file__).resolve().parents[1] / "docs/evaluation/v33/demo"


def test_native_agent_delivery_and_open(tmp_path):
    result = grade(DEV, DEMO, tmp_path / "evidence")
    assert result["status"] == "pass" and result["passed"]
    assert all(result["gates"].values())
    probes = result["electrical"]["probes"]
    assert len(probes) == 63 and max(p["delta"] for p in probes) < 1e-9
    data = parse((DEMO / "design.json").read_bytes())
    data["tracks"].pop()
    kit.write(tmp_path / "open", kit.artifacts("T00", canonical(data)))
    result = grade(DEV, tmp_path / "open", tmp_path / "measured")
    assert result["status"] == "physical_failure" and result["physical"]["opens"] > 0
    assert result["gates"]["behavior"] is None
    (tmp_path / "open" / kit.SCH).write_bytes((DEMO / kit.SCH).read_bytes() + b"\n")
    result = grade(DEV, tmp_path / "open", tmp_path / "bad")
    assert result["status"] == "invalid_artifact" and "engines" not in result


def test_native_blind_qualification_on_public_bridge(tmp_path):
    first = baselines.choose(DEV, "search")
    other = baselines.layout("bridge", "680R", "1k", "100n", split=True)
    records = vault.qualify(DEV, [first, other], tmp_path)
    assert {k: v["status"] for k, v in records.items()} == vault.CONTROL
    assert records["first"]["saved"] != records["second"]["saved"]


@pytest.mark.parametrize("family", ["mix", "split"])
@pytest.mark.parametrize("arm", ["fixed", "search"])
def test_native_public_three_port_baselines_preserve_connectivity(family, arm, tmp_path):
    # Exercise both terminal roles using only the public bridge's frequencies.
    from copy import deepcopy

    task = deepcopy(DEV)
    task.update(family=family, id="Q00")
    for i, case in enumerate(task["cases"]):
        case["checks"] = {"out": [0, 2]}
        if family == "mix":
            case["aux"] = (-0.5, 1)[i % 2]
        else:
            case["checks"]["a"] = [0, 2]
    design = baselines.choose(task, arm)
    kit.write(tmp_path / "delivery", kit.artifacts("Q00", canonical(design)))
    record = grade(task, tmp_path / "delivery", tmp_path / "check")
    assert record["status"] == "pass", record
    assert record["physical"]["drc"] == {}
