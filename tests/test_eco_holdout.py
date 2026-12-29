import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from copperloop.board import read_board
from copperloop.eco.paired import stress
from copperloop.eco.paired.midi import MIDI
from copperloop.eco.paired.orders import PAIRS, Proposal
from copperloop.eco.paired.planner import measure
from copperloop.eco.paired.report import audit_trial
from copperloop.eco.paired.runner import export
from copperloop.real.sources import DEFAULT_CACHE, SOURCES
from copperloop.routing.board import Case, Scene

DOC = Path(__file__).resolve().parents[1] / "docs/eco/holdout"


def archive():
    return json.loads((DOC / "summary.json").read_bytes())


def test_holdout_is_disjoint_and_all_failures_remain():
    data = archive()
    assert set(data["cases"]) == {"E13"} and "E13" not in PAIRS
    case = data["cases"]["E13"]
    assert case["view"]["order"]["source"] == SOURCES["midi"]["commit"]
    assert case["view"]["fixed_length_mm"] == [12.7304, 0, 9.0786, 0]
    assert len(case["rows"]) == 38
    assert all(len(r["attempts"]) == 4 and len(r["probes"]) == 1 for r in case["rows"])
    stats = stress.audit(data)
    assert stats == json.loads((DOC / "statistics.json").read_bytes())
    assert stats["totals"]["blocked"] == stats["totals"]["neither"] == 19
    trial = json.loads((DOC / "calibration.json").read_bytes())
    audit_trial(trial, case["view"], MIDI)
    assert trial["grade"]["passed"]
    assert all(trial["proposal"] != t["proposal"] for row in case["rows"] for t in row["attempts"])


def test_holdout_rejects_changed_source_and_terminal():
    d = archive()
    d["cases"]["E13"]["view"]["order"]["terminals"][1] = "J4.3"
    with pytest.raises(ValueError, match="work order"):
        stress.audit(d)
    d["design"]["cases"] = ["E10"]
    with pytest.raises(ValueError, match="design"):
        stress.audit(d)


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "midi" / SOURCES["midi"]["commit"]).exists(),
    reason="requires KiCad and the pinned MIDI board",
)
def test_real_header_requires_an_explicit_plated_terminal(tmp_path):
    before, view = export(tmp_path, MIDI, DEFAULT_CACHE)
    assert view == archive()["cases"]["E13"]["view"]
    root = read_board(before)
    c = MIDI.routes[1]
    plain = Case(c.level, c.objective, c.signal, c.width, c.window)
    with pytest.raises(ValueError, match="front SMD"):
        Scene(root, plain)
    with pytest.raises(ValueError):
        Scene(root, replace(c, terminal="J4.4"))
    assert set(Scene(root, c).pins) == {"R6.2", "J4.2"}
    witness = json.loads((DOC / "calibration.json").read_bytes())
    p = Proposal.model_validate(witness["proposal"])
    assert measure(root, before, MIDI, tmp_path / "control", p) == witness
