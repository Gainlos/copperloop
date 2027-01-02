"""End-to-end sampled controller checks in the Linux engine job."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from copperloop.engineering.review import fingerprint
from copperloop.multiplex import native as base
from copperloop.multiplex import nodal
from copperloop.revision import core
from copperloop.sampling import contract, dynamic, native, participant, review, study, switch

pytestmark = pytest.mark.skipif(
    not (sys.platform == "linux" and shutil.which("kicad-cli") and shutil.which("ngspice")),
    reason="pinned Linux worker",
)


@pytest.mark.parametrize(
    "key,clock,expected",
    [
        ("S3/joint", None, "pass"),
        ("S3/keep", None, "acquisition_failure"),
        ("X/joint", (24, 40, 2), "deadline"),
        ("X/joint", (), "invalid_firmware"),
    ],
)
def test_native_rom_and_sampling(tmp_path, monkeypatch, key, clock, expected):
    job = key.split("/")[0] + "/B"
    plan = participant.solve_input(study.question(key))
    files = study.emit(plan, "B")
    if clock is not None:
        files[contract.ROM] = (
            participant.encode(contract.CUTS, clock).encode() if clock else b"00000000"
        )
    source = base.source()
    mounts = {"/pristine": tmp_path / "before", "/delivery": tmp_path / "after"}
    core._write_snapshot(mounts["/pristine"], source.snapshot)
    core._write_snapshot(mounts["/delivery"], files)
    cfg = dict(
        mode="controlled",
        job=job,
        paths=source.paths,
        source=source.source(),
        submitted=fingerprint(files),
    )
    with monkeypatch.context() as patch:
        for module in (native, base):
            patch.setattr(module, "Path", mounts.__getitem__)
        r = native.grade(cfg, tmp_path / "grading")
    assert r["static"]["status"] == "pass"
    assert r["status"] == expected
    review.grade(job, files, dict(job=job, submitted=fingerprint(files), **r))
    if clock is None:
        assert r["measurement"]["trials"] == 65536
        assert r["simulation"]["status"] == "confirmed"
    else:
        assert "measurement" not in r


def test_native_previous_convergence_failures(tmp_path):
    path = Path(__file__).resolve().parents[1] / "docs/evaluation/v61/CONVERGENCE.md"
    records = json.loads(path.read_text().split("```json\n")[1].split("```")[0])
    cases = []
    for row in records:
        batch = nodal.corners(row["profile"], row["design"], row["extra_pf"])
        case = {k: row[k] for k in ("before", "after", "pre", "schedule", "samples")}
        case["corner"] = next(c for c in batch if c["id"] == row["id"])
        for pair, calculated in zip(case["samples"], dynamic.measure_case(case), strict=True):
            assert pair == pytest.approx(calculated, rel=0, abs=2e-13)
        cases.append(case)
    assert len(cases) == 8
    r = switch.run(cases, tmp_path / "stress")
    assert r["status"] == "confirmed" and r["case_count"] == 8
    assert switch.audit(cases, r)
