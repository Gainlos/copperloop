"""Real KiCad and ngspice path for an active replacement and physical controls."""

import shutil
import sys

import pytest

from copperloop.comparator import archive, assembly, controls, native, review
from copperloop.engineering import review as project
from copperloop.revision import core

pytestmark = pytest.mark.skipif(
    not (sys.platform == "linux" and shutil.which("kicad-cli") and shutil.which("ngspice")),
    reason="pinned Linux worker",
)


@pytest.mark.parametrize(
    "case",
    ["open_output", "restore", "removed_trace", "wrong_board_part", "wrong_bom", "left_only"],
)
def test_native_active_replacement(case, tmp_path, monkeypatch):
    labels, files = controls.assignments()[case]
    job = ",".join(sorted(labels))
    source = assembly.source()
    mounts = {"/pristine": tmp_path / "base", "/delivery": tmp_path / "final"}
    core._write_snapshot(mounts["/pristine"], source.snapshot)
    core._write_snapshot(mounts["/delivery"], files)
    cfg = dict(
        source=source.source(),
        mode="controlled",
        paths=source.paths,
        job=job,
        submitted=project.fingerprint(files),
    )
    with monkeypatch.context() as patch:
        patch.setattr(native, "Path", mounts.__getitem__)
        result = native.grade(cfg, tmp_path / "engine")
    assert project.files(mounts["/pristine"]) == source.snapshot
    assert project.files(mounts["/delivery"]) == files
    assert archive.status(result, labels) == controls.EXPECTED[case]
    record = dict(result, job=job, submitted=cfg["submitted"])
    review.grade(job, files, record)
    assert (tmp_path / "engine" / "cad" / "terminals.xml").is_file()
    if case in ("restore", "open_output", "left_only"):
        assert result["physical"]["engine"]["types"] == {}
        assert result["physical"]["drive"] == "open_collector"
        for response in result["responses"].values():
            assert response["simulation"]["status"] == "confirmed"
            assert response["simulation"]["case_count"] == 17
    if case == "open_output":
        assert not result["responses"]["normal"]["model"]["checks"]["high"]
    if case == "left_only":
        assert result["responses"]["left"]["status"] == "pass"
        assert result["responses"]["eco"]["status"] == "functional_failure"
