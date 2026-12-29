"""A registered comparison on one additional board, isolated from the frozen panel."""

import json
import shutil
from dataclasses import replace
from math import ceil, sqrt
from pathlib import Path

import pytest
from sexpdata import loads
from shapely import Polygon

from copperloop.board import children, read_board
from copperloop.cli import arguments
from copperloop.eco.paired import stress
from copperloop.eco.paired.orders import Proposal
from copperloop.eco.paired.planner import measure
from copperloop.eco.paired.protocols import BILATERAL, THERMOSTAT, TRANSLATE, registry
from copperloop.eco.paired.report import audit_trial
from copperloop.eco.paired.runner import export
from copperloop.eco.paired.thermo import THERMO
from copperloop.eco.paired.verifier import integrity
from copperloop.eco.report import render
from copperloop.placement.board import courtyard, footprint, parts
from copperloop.real.edit import describe, planes, select
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

DOC = Path(__file__).resolve().parents[1] / "docs/eco/thermo"
CACHE = DEFAULT_CACHE / "thermo" / PLACEMENT_SOURCES["thermo"]["commit"]


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def test_protocol_pinned_before_evaluation_and_separate_from_development():
    data, plan = saved("summary"), saved("plan")
    assert data["protocol"] == plan["protocol"] == THERMOSTAT
    assert data["design"] == plan["design"] == stress.design(["E14"], THERMOSTAT)
    assert list(registry(THERMOSTAT)) == list(data["cases"]) == ["E14"]
    assert data["cases"]["E14"]["view"] == plan["view"]
    assert set(registry(BILATERAL)) == set(registry(TRANSLATE)) == {"E10", "E11", "E12", "E13"}
    prior = saved("../bilateral/summary")["design"]
    assert {k: v for k, v in prior.items() if k not in ("cases", "midi")} == {
        k: v for k, v in data["design"].items() if k not in ("cases", "thermo")
    }
    assert arguments(["eco", "thermo", "--case", "E14"]).cases == ["E14"]
    for cmd, case in (("bilateral", "E14"), ("thermo", "E13")):
        with pytest.raises(SystemExit):
            arguments(["eco", cmd, "--case", case])


def test_caps_are_derived_from_the_unmoved_pin_centres():
    view = saved("plan")["view"]
    assert view["order"] == THERMO.public()
    assert view["order"]["terminals"] == ["A1.5", None, None, "J1.3"]
    spans = []
    for pins in view["pins"]:
        a, b = pins.values()
        short, long = sorted(abs(x - y) for x, y in zip(a, b, strict=True))
        spans.append(long + (sqrt(2) - 1) * short)
    left, right = sum(spans[:2]), sum(spans[2:])
    assert THERMO.length == ceil(4 * 1.05 * max(left, right)) / 4
    assert THERMO.skew == ceil(4 * abs(left - right)) / 4
    for slot, body in zip(THERMO.slots, view["bodies"], strict=True):
        assert slot[2:] == pytest.approx(body[2:])
        assert (slot[2] - slot[0], slot[3] - slot[1]) == pytest.approx((0.6, 0.6))


def test_all_losses_survive_audit_and_match_the_contact_log(tmp_path):
    data = saved("summary")
    case = data["cases"]["E14"]
    calibration = saved("calibration")
    audit_trial(calibration, case["view"], THERMO)
    assert calibration["grade"]["passed"]
    stats = stress.audit(data)
    assert stats == saved("statistics")
    assert stats["totals"]["lost"] == 18 and stats["totals"]["gained"] == 0
    rows = case["rows"]
    assert len(rows) == 38
    trials = [t for r in rows for t in r["attempts"]]
    assert len(trials) == 112
    assert len({json.dumps(t["proposal"], sort_keys=True) for t in trials}) == 7
    assert all(t["proposal"] != calibration["proposal"] for t in trials)
    for g, a, b in zip(stats["groups"], rows[::2], rows[1::2], strict=True):
        assert a["probes"] == b["probes"] and len(a["probes"]) == 1
        assert len(a["probes"][0]["sites"]) == 6
        assert a["attempts"][0] == b["attempts"][0] and len(a["attempts"]) <= 4
        if not g["diverged_at"]:
            assert g["index"] == 13 and a["attempts"] == b["attempts"] and len(b["attempts"]) == 1
            continue
        assert a["replies"][-1]["passed"] and len(b["attempts"]) == 4
        assert all(r["problems"]["overlaps"] == [["R1", "U1"]] for r in b["replies"])
        first = g["translations"][0]
        assert first["submission"] == g["diverged_at"] and first["movers"] == ["R1"]
        accepted = a["attempts"][first["submission"] - 1]
        assert accepted["proposal"]["a"] == accepted["proposal"]["b"] == first["offset"]
        assert accepted["grade"]["passed"]
    assert "courtyards" not in case["view"]
    render(tmp_path, dict(**data, stats=stats), stats, "stress.html")
    page = (tmp_path / "index.html").read_text()
    assert "focusSites();" in page and "/*__FRAME__*/" not in page and "V0.7.22" in page


def test_rule_area_is_protected_but_not_a_net_plane():
    root = loads("""(kicad_pcb
       (zone (uuid "a") (layers "F.Cu" "B.Cu") (keepout (tracks not_allowed)))
       (zone (uuid "b") (net "/GND") (layer "F.Cu") (connect_pads (clearance 0.3))
       (polygon (pts (xy 0 0)(xy 2 0)(xy 2 1)(xy 0 1)))))""")
    assert list(planes(root)) == ["a", "b"]
    assert [z["uuid"] for z in describe(root)["zones"]] == ["b"]
    from copperloop.real.edit import Edit

    assert (
        select(root, Edit(action="clearance", layer="F.Cu", net="/GND", clearance_mm=0.35))
        is planes(root)["b"]
    )


@pytest.mark.skipif(
    not shutil.which("kicad-cli") or not CACHE.exists(),
    reason="requires KiCad and verified thermostat files",
)
def test_rebuild_calibration_rejections_and_report_geometry(tmp_path):
    before, view = export(tmp_path, THERMO, DEFAULT_CACHE)
    assert view == saved("plan")["view"]
    root = read_board(before)
    assert len(planes(root)) == 4 and len(describe(root)["zones"]) == 2
    expected = {
        k: [round(x, 6) for x in g.bounds]
        for k, g in parts(root)
        if k not in THERMO.placement.refs
        and min(g.distance(courtyard(footprint(root, n))) for n in THERMO.placement.refs) < 4.2
    }
    asset = Path(stress.__file__).resolve().parents[1] / "fixture_geometry.json"
    assert expected == {
        name: list(Polygon(points).bounds)
        for name, points in json.loads(asset.read_bytes())["E14"].items()
    }
    for i, setup in enumerate(saved("discarded")):
        old = replace(THERMO, slots=tuple(tuple(s) for s in setup["slots"]))
        for j, t in enumerate(setup["trials"]):
            assert not t["grade"]
            assert (
                measure(
                    root,
                    before,
                    old,
                    tmp_path / f"old-{i}-{j}",
                    Proposal.model_validate(t["proposal"]),
                )
                == t
            )
    trial = saved("calibration")
    assert (
        measure(root, before, THERMO, tmp_path / "ok", Proposal.model_validate(trial["proposal"]))
        == trial
    )
    candidate = read_board(tmp_path / "ok" / "submission.kicad_pcb")
    candidate.remove(next(z for z in children(candidate, "zone") if children(z, "keepout")))
    assert not integrity(root, THERMO, candidate)
