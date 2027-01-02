"""Public export, bounded input, RC cross-checks and negative control accounting."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from copperloop.cli import main
from copperloop.design import audit, contract, controls, grade, network, solver
from copperloop.functional import analysis, spec
from copperloop.functional.fixture import InvalidArtifact

ARCHIVE = Path(__file__).parents[1] / "docs/evaluation/v16/controls"


def test_public_brief_starts_without_a_network_or_layout(tmp_path):
    folder = tmp_path / "bundle"
    assert main(["design", "export", "D04", "--out", str(folder)]) == 0
    assert sorted(p.name for p in folder.iterdir()) == [
        "design.json",
        "instruction.md",
        "requirements.json",
    ]
    assert contract.read(folder / "design.json")[0] == contract.BLANK
    public = json.loads((folder / "requirements.json").read_bytes())
    assert "parts" not in public and "R1" not in json.dumps(public)
    assert public["scenarios"] == json.loads(json.dumps(spec.TASKS["F04"].public()["scenarios"]))
    assert all(t.public()["stock"] == public["stock"] for t in contract.TASKS.values())


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda x: x.update(script="ignore me"), "design_fields"),
        (lambda x: x["netlist"].update(R1=["VIN", "VIN"]), "endpoints"),
        (lambda x: x["netlist"].update(R1=["VIN", "Vfoo\n.end"]), "endpoints"),
        (lambda x: x["place"].update(R1=[True, 8, "H"]), "location"),
        (lambda x: x["place"].update(R1=[40, 8, "H"]), "outside_outline"),
        (lambda x: x["tracks"][0].update(points=[[1, 1], [2, 3]]), "track_direction"),
        (lambda x: x["tracks"][0].update(layer="B.Cu\n"), "track_layer_or_net"),
        (lambda x: x["bom"].update(R1="10n"), "catalogue"),
        (lambda x: x["bom"].update(R1="2k\n.shell"), "catalogue"),
        (lambda x: x["bom"].clear(), "component_set"),
    ],
)
def test_unsafe_or_ambiguous_design_rejected_before_native_execution(tmp_path, change, expected):
    data = dict(solver._layout(("R",)), bom={"R1": "10k"})
    change(data)
    path = tmp_path / "design.json"
    path.write_text(json.dumps(data))
    evidence = tmp_path / "private"
    r = grade.evaluate(contract.TASKS["D01"], path, evidence)
    assert r["status"] == "invalid_artifact" and r["reason"] == expected
    assert not r["artifacts"]


def test_duplicate_key_size_and_symlink(tmp_path):
    with pytest.raises(InvalidArtifact, match="duplicate_key"):
        contract.decode(b'{"bom":{"R1":"10k","R1":"15k"}}')
    with pytest.raises(InvalidArtifact, match="too_large"):
        contract.decode(b" " * 32769)
    link = tmp_path / "shortcut"
    link.symlink_to(ARCHIVE / "summary.json")
    with pytest.raises(InvalidArtifact, match="linked"):
        contract.read(link)


def test_floating_dc_and_signal_through_ground_are_unmeasurable():
    t = network.electrical(
        contract.TASKS["D03"], {"C1": ["VIN", "B"], "C2": ["B", "OUT"]}, {"C1": "22n", "C2": "22n"}
    )
    assert network.problems(t) == ["floating_dc/B"]
    with pytest.raises(ValueError):
        network.samples(t)
    t = network.electrical(
        contract.TASKS["D01"],
        {"R1": ["VIN", "GND"], "R2": ["GND", "OUT"]},
        {"R1": "2k", "R2": "2k"},
    )
    assert "no_signal_path" in network.problems(t)


@pytest.mark.parametrize("key", spec.TASKS)
def test_nodal_modes_agree_with_closed_form_for_every_prior_selection(key):
    task = spec.TASKS[key]
    opts = analysis.enumerate_options(task)
    reference = analysis.predict(task, opts)
    for scene, check, values in network.predict(task, opts):
        for i, (label, _) in enumerate(spec.corners(task)):
            np.testing.assert_allclose(
                values[:, i], reference.pop((scene, label, check)), atol=1e-12, rtol=0
            )
    assert not reference


def test_search_has_no_task_key_lookup_and_graph_labels_are_irrelevant():
    brief = replace(contract.TASKS["D04"], key="anonymous", brief="new label")
    designs, _ = solver.solve(brief)
    graph = designs["alternate"]
    first = network.electrical(brief, graph["netlist"], graph["bom"])
    flipped = {
        r: [x.replace("A", "B") for x in reversed(ends)] for r, ends in graph["netlist"].items()
    }
    second = network.electrical(brief, flipped, graph["bom"])
    assert network.graph_key(first) == network.graph_key(second)
    assert network.samples(first) == pytest.approx(network.samples(second))
    assert len(designs["joint"]["bom"]) == 2


def test_summary_and_wrong_counts_fail_closed():
    r = audit.check(ARCHIVE)
    assert r["probes"] == 530 and r["accepted"] and not r["disagreements"]
    assert r["passes"] == dict(blank=0, link=0, divider=1, joint=4, alternate=4)
    study = controls.plan()
    records = json.loads((ARCHIVE / "measurements.json").read_bytes())
    with pytest.raises(ValueError):
        audit.summarize(study, records[:-1])
    records[1]["evidence"]["values"][0] = 100
    records[7]["evidence"] = dict(issue="missing")
    records[-1]["evidence"] = dict(issue="runtime_error")
    altered = audit.summarize(study, records)
    assert altered["disagreements"] and not altered["accepted"]
    assert altered["counts"]["missing"] == altered["counts"]["runtime_error"] == 1
