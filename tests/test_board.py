import subprocess
from unittest.mock import patch

import pytest
from shapely import box

from copperloop.board import (
    Pour,
    grade,
    inspect_board,
    kicad,
    read_board,
    target_rect,
    write_candidate,
)

CLEAN = {"violations": [], "unconnected_items": []}
TARGET = box(1, 1, 11, 11)


@pytest.mark.parametrize(
    "bad",
    [
        {"layer": "Edge.Cuts"},
        {"net": "VCC"},
        {"inset_mm": -1},
        {"clearance_mm": 0.05},
        {"clearance_mm": float("nan")},
        {"path": "/tmp/other"},
    ],
)
def test_invalid_plans(bad):
    with pytest.raises(ValueError):
        Pour(**bad)


def test_noop_fails_even_with_clean_drc(bare):
    score = grade(bare, Pour(), TARGET, CLEAN)
    assert score["checks"]["drc_clean"]
    assert not score["passed"] and score["coverage_pct"] == 0


def test_verify_target_not_only_label(filled):
    assert grade(filled, Pour(), TARGET, CLEAN)["passed"]
    assert not grade(filled, Pour(layer="B.Cu"), TARGET, CLEAN)["passed"]
    assert not grade(filled, Pour(clearance_mm=0.5), TARGET, CLEAN)["passed"]
    assert not grade(filled, Pour(), box(1, 1, 10, 10), CLEAN)["passed"]
    filled.write_text(filled.read_text().replace("GND", "3V3"))
    assert not grade(filled, Pour(), TARGET, CLEAN)["passed"]


def test_repeated_faces_do_not_double_count(filled):
    before = filled.read_text()
    end = before.index("(filled_polygon")
    partial = '(filled_polygon (layer "F.Cu") (pts (xy 1 1)(xy 7 1)(xy 7 11)(xy 1 11)))'
    filled.write_text(before[:end] + partial * 2 + "))")
    result = grade(filled, Pour(), TARGET, CLEAN)
    assert result["coverage_pct"] == 60
    assert result["checks"]["boundary_and_clearance"] and not result["passed"]


def test_drc_is_an_independent_gate(filled):
    for key, values in (("violations", [{"severity": "error"}]), ("unconnected_items", [{}])):
        score = grade(filled, Pour(), TARGET, {**CLEAN, key: values})
        assert score["coverage_pct"] == 100 and not score["passed"]
    warning = grade(filled, Pour(), TARGET, {**CLEAN, "violations": [{"severity": "warning"}]})
    assert warning["warnings"] == 1 and warning["passed"]


def test_writing_preserves_source_and_rejects_overwrite(bare):
    source = bare.read_bytes()
    dest = bare.parent / "after.kicad_pcb"
    write_candidate(bare, dest, Pour())
    assert bare.read_bytes() == source
    with pytest.raises(FileExistsError):
        write_candidate(bare, dest, Pour())
    with pytest.raises(ValueError, match="zone-free"):
        inspect_board(dest)
    assert not grade(dest, Pour(), TARGET, CLEAN)["passed"]  # outline only, no fill


def test_unsupported_geometry_and_missing_net(bare):
    source = bare.read_text()
    bare.write_text(source.replace("gr_rect", "gr_arc"))
    with pytest.raises(ValueError, match="rectangular"):
        inspect_board(bare)
    bare.write_text(source.replace("GND", "OTHER"))
    with pytest.raises(ValueError, match="GND"):
        inspect_board(bare)
    bare.write_text(source.replace("12 12", "2 2"))
    with pytest.raises(ValueError, match="no copper"):
        target_rect(read_board(bare), Pour())


def test_cli_timeout(tmp_path):
    with (
        patch("copperloop.board.shutil.which", return_value="kicad-cli"),
        patch(
            "copperloop.board.subprocess.run",
            side_effect=subprocess.TimeoutExpired("kicad-cli", 60),
        ),
        pytest.raises(RuntimeError, match="timed out"),
    ):
        kicad("version", cwd=tmp_path)


@pytest.mark.parametrize("entity", ["segment", "arc", "via"])
def test_routing_changes_fail_independently(filled, tmp_path, entity):
    source = tmp_path / "source.kicad_pcb"
    source.write_text(filled.read_text().replace("(zone ", f"({entity} (net 1)) (zone "))
    result = grade(filled, Pour(), TARGET, CLEAN, original=source)
    assert not result["checks"]["routing_preserved"]
    assert not result["passed"]


def test_threshold_checked_before_rounding(filled):
    filled.write_text(filled.read_text().replace("(xy 11 ", "(xy 10.99999 ", 4))
    result = grade(filled, Pour(), TARGET, CLEAN, min_coverage=100)
    assert result["coverage_pct"] == 100
    assert not result["checks"]["minimum_coverage"]
