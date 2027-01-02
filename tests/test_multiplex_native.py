"""Exercise the synthetic carrier with KiCad 10.0.8 and ngspice 44.2 on Linux."""

import json
import shutil
import sys
from hashlib import sha256

import pytest

from copperloop.engineering import review
from copperloop.multiplex import controls, native, replay
from copperloop.revision import core

pytestmark = pytest.mark.skipif(
    not (sys.platform == "linux" and shutil.which("kicad-cli") and shutil.which("ngspice")),
    reason="requires the pinned Linux KiCad and ngspice job",
)

PHYSICAL = ("unmodified", "broken", "old_value", "missing_order")
DECODER = ("isolated_near", "isolated_far", "shunt_near", "shunt_far", "bad_threshold")
ELECTRICAL = {"identical_weights": ("gap", 1), "pulse": ("glitch", 5), "settling": ("settle", 43)}


@pytest.fixture(scope="module")
def cases():
    items = controls.assignments()
    assert items.keys() == {*PHYSICAL, *DECODER, *ELECTRICAL}
    return items


@pytest.fixture
def recorded(label, cases, tmp_path, monkeypatch):
    job, files = cases[label]
    source = native.source()
    mounts = {"/pristine": tmp_path / "pristine", "/delivery": tmp_path / "delivery"}
    core._write_snapshot(mounts["/pristine"], source.snapshot)
    core._write_snapshot(mounts["/delivery"], files)
    cfg = dict(
        mode="controlled",
        job=job,
        paths=source.paths,
        source=source.source(),
        submitted=review.fingerprint(files),
    )
    root = tmp_path / "grade"
    # Redirect only grade's two mount literals. Native readback still writes,
    # refills, saves and reopens the two independent copies in the grading root.
    with monkeypatch.context() as patch:
        patch.setattr(native, "Path", mounts.__getitem__)
        record = native.grade(cfg, root)
    assert review.files(mounts["/pristine"]) == source.snapshot
    assert review.files(mounts["/delivery"]) == files
    assert record["status"] == controls.EXPECTED[label]
    physical = record["physical"]
    for side in ("before", "after"):
        pcb = root / side / source.paths["pcb"]
        assert sha256(pcb.read_bytes()).hexdigest() == physical[side]["saved"]
        for artifact in ("erc.json", "terminals.xml", "drc.json"):
            assert (pcb.parent / artifact).stat().st_size > 0
    assert not physical["before"]["types"]
    assert physical["before"]["structure"]["linked"] == 3
    if label not in PHYSICAL:
        assert all(physical["checks"].values())
        assert not physical["after"]["types"]
        assert physical["after"]["structure"]["linked"] == 8
        sim = record["simulation"]
        assert sim["ngspice"] == "44.2" and sim["status"] == "confirmed"
        assert not sim["errors"] and not sim["disagreements"]
        requests = record["requests"]
        assert sim["case_count"] == len(requests) > 0
        for phase in ("dc", "tran"):
            assert [row["id"] for row in sim["observations"][phase]] == [r["id"] for r in requests]
        assert replay.audit(
            job.split("/")[0],
            physical["design"],
            record["extra_pf"],
            record["measurement"],
            requests,
            sim,
        )
    return record


@pytest.mark.parametrize("label", PHYSICAL)
def test_native_multiplex_physical_controls(label, recorded, tmp_path):
    assert recorded["status"] == "physical_failure"
    assert {"measurement", "requests", "simulation", "decoder_margins"}.isdisjoint(recorded)
    assert not (tmp_path / "grade" / "spice").exists()
    board = recorded["physical"]
    checks = board["checks"]
    if label == "unmodified":
        assert board["before"]["saved"] == board["after"]["saved"]
        assert not checks["readback"]
    elif label == "broken":
        assert not checks["clean"] and board["after"]["violations"]["opens"]["error"] > 0
        pcb = tmp_path / "grade" / "after" / native.source().paths["pcb"]
        drc = json.loads((pcb.parent / "drc.json").read_bytes())
        assert any(v["severity"] == "error" for v in drc["unconnected_items"])
    elif label == "old_value":
        assert not checks["legacy"] and not checks["protected"]
    else:
        assert label == "missing_order"
        assert {k for k, ok in checks.items() if not ok} == {"assembly"}


@pytest.mark.parametrize("label", DECODER)
def test_native_multiplex_readback_and_decoder(label, recorded):
    board = recorded["physical"]
    isolated = not label.startswith("shunt")
    assert board["design"] == (controls.ISOLATED if isolated else controls.SHUNT)
    assert board["site"] == recorded["extra_pf"] == (10 if label.endswith("far") else 1)
    assert board["after"]["structure"]["nets"] == (5 if isolated else 4)
    assert board["geometry"]["segments"] == (7 if isolated else 9)
    assert recorded["measurement"]["status"] == "certified"
    assert len(recorded["decoder_margins"]) == 3
    if label == "bad_threshold":
        assert board["thresholds"] == [0.01, 0.02, 0.03]
        assert recorded["status"] == "decoder_failure"
        assert min(recorded["decoder_margins"]) < 0
    else:
        assert recorded["status"] == "pass"
        assert min(recorded["decoder_margins"]) >= 0


@pytest.mark.parametrize("label", ELECTRICAL)
def test_native_multiplex_electrical_rejection(label, recorded):
    failure, extra = ELECTRICAL[label]
    assert recorded["status"] == "electrical_failure"
    assert recorded["extra_pf"] == extra
    measurement = recorded["measurement"]
    assert measurement["status"] == "failed"
    assert measurement["endpoint"]["failures"] == [failure]
    assert failure in measurement["bounds"]["failures"]
