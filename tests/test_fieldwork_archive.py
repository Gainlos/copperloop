from copy import deepcopy
from pathlib import Path

import pytest
from shapely import box

from copperloop.blind.workorder import parse
from copperloop.fieldwork import archive, region, verification
from copperloop.lineage import gateway
from copperloop.transferlab import board
from copperloop.transferlab.contract import JOBS

F = Path(__file__).resolve().parents[1] / "docs/evaluation/v51"


@pytest.fixture(scope="module")
def data():
    return parse((F / "measurements.json").read_bytes())


def test_public_assignment_bound_to_all_cases():
    report = archive.load(F)
    t = report["totals"]
    assert (t["orders"], t["projects"], t["attempts"], t["model_calls"]) == (4, 3, 12, 0)
    assert t["queries"] == 114 and t["peak_frame"] <= 32768
    assert t["submitted"] == 10 and t["passes"] == 6
    assert t["by_arm"]["full"] == {"pass": 4}
    assert t["by_arm"]["obstacle"] == {"pass": 2, "declined": 2}
    assert t["changed_by_mask"] == 3 and t["surviving_moves"] == 2
    assert t["by_arm"]["masked"] == {"physical_failure": 3, "disputed": 1}
    conflict = report["rows"]["PWR10-cc/masked"]
    assert conflict["observed"] == ["physical_failure", "physical_failure"]
    assert all(p["unchanged_blocked"] for p in report["pairs"].values())


def test_geometry_restriction_includes_tracks_vias_and_courtyards(data):
    job = "CTL01-cc"
    proposal = data["decisions"][job + "/full"]["submission"]["channels"]
    block = region.obstruction(job, proposal)
    scene = board.geometry(JOBS[job], proposal)
    x, y, _ = scene["placements"]["TP701"]
    assert tuple(box(*block).centroid.coords[0]) == pytest.approx((x, y))
    assert "TP701" in region.inspect(job, proposal, block)["contacts"]

    def small(p):
        x, y = p[:2]
        return [x - 0.01, y - 0.01, x + 0.01, y + 0.01]

    for ref, pos in scene["placements"].items():
        assert ref in region.inspect(job, proposal, small(pos))["contacts"]
    for i, via in enumerate(scene["vias"]):
        assert "via_" + str(i) in region.inspect(job, proposal, small(via["at"]))["contacts"]
    for i, trace in enumerate(scene["tracks"]):
        assert (
            f"trace_{i}_0" in region.inspect(job, proposal, small(trace["points"][0]))["contacts"]
        )
    assert region.inspect(job, proposal, [1, 1, 2, 2])["clear"]


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        ("window", "page_sequence"),
        ("extra", "boundary"),
        ("frame", "call_budget"),
        ("budget", "search_budget"),
        ("coverage", "search_budget"),
        ("brief", "fixture_binding"),
    ],
)
def test_suppressed_or_forged_sensor_observation_cannot_be_claimed_as_full(data, field, reason):
    row = deepcopy(data["decisions"]["CTL01-cc/full"])
    if field == "window":
        row["queries"][-1]["args"]["offset"] = 0
    elif field == "extra":
        row["environment"]["modules"].append("reference.py")
    elif field == "frame":
        row["trace"]["sent"][0] = 32769
    elif field == "budget":
        row["submission"]["steps"] += 1
    elif field == "coverage":
        row["submission"]["coverage"] = "outline_only"
        row["trace"]["received"][-1] = len(gateway.wire(dict(submission=row["submission"])))
    else:
        row["queries"][0]["response"] = "0" * 64
    with pytest.raises(ValueError, match=reason):
        verification.conversation("CTL01-cc", "full", row)


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        ("proposal", "receipt_binding"),
        ("keepout", "keepout_assignment"),
        ("native", "native_failure"),
        ("clearance", "region_drift"),
        ("status", "grade_drift"),
        ("decline", "refusal"),
    ],
)
def test_grade_binding(data, field, reason):
    d = deepcopy(data)
    if field == "proposal":
        d["decisions"]["CTL01-cc/full"]["submission"]["channels"][0]["series_k"] = 390
    elif field == "keepout":
        d["decisions"]["CTL01-cc/obstacle"]["keepout"][0] += 0.2
    elif field == "native":
        d["grades"]["PWR10-cc/masked"]["native"]["status"] = "pass"
    elif field == "clearance":
        d["grades"]["CTL01-pull/obstacle"]["region"]["margin_mm"] = 999
    elif field == "status":
        d["grades"]["CTL01-cc/full"]["status"] = "physical_failure"
    else:
        d["grades"]["PWR05-pull/obstacle"]["status"] = "pass"
    with pytest.raises(ValueError, match=reason):
        verification.inspect(F, d)


def test_dispute_never_silently_overwrites_a_saved_board(data):
    trial = deepcopy(data)
    trial["grades"]["CTL01-cc/full"]["native"]["physical"]["after"]["saved"] = "0" * 64
    result = archive.compare(F, data, trial)
    assert result["rows"]["CTL01-cc/full"]["status"] == "disputed"
    assert not result["totals"]["identical"] and result["totals"]["passes"] == 5
