"""Synthetic P01-format edits. No archive, baseline, verifier or native executable."""

from copy import deepcopy

import pytest

from copperloop.blind.workorder import canonical, parse
from copperloop.engineering.rail import check
from copperloop.repair import copper, power


def wire(net, layer, *points):
    return dict(net=net, layer=layer, points=list(points))


def layout(x=35):
    req = dict(
        grid_mm=1.27,
        ports={"J1": [3, 4, "V"], "J2": [39, 4, "V"], "J3": [x, 18, "V"]},
        existing=dict(
            bom={"R1": "220R", "C1": "100n"},
            netlist={"R1": ["VIN", "OUT"], "C1": ["OUT", "GND"]},
            place={"R1": [13, 4, "H"], "C1": [27, 4, "V"]},
            tracks=[
                wire("VIN", "F.Cu", [3, 4], [13, 4]),
                wire("OUT", "F.Cu", [19, 4], [27, 4], [39, 4]),
                wire("GND", "B.Cu", [3, 10], [27, 10], [39, 10]),
            ],
        ),
    )
    patch = dict(
        netlist={"R3": ["VIN", "B"], "C3": ["B", "GND"]},
        bom={"R3": "470R", "C3": "220n"},
        place={"R3": [13, 18, "H"], "C3": [28, 18, "V"]},
        tracks=[
            wire("VIN", "F.Cu", [13, 4], [13, 18]),
            wire("B", "F.Cu", [19, 18], [28, 18], [x, 18]),
            wire("GND", "B.Cu", [27, 10], [25, 12], [25, 24], [28, 24]),
            wire("GND", "F.Cu", [28, 24], [x, 24]),
        ],
    )
    return req, patch


def symptoms(n=1):
    return dict(
        status="issues",
        issues=["opens"],
        reports=dict(opens=n),
        requirements=[],
        electrical_scope="blocked_by_project",
        checks={"opens": False},
    )


@pytest.mark.parametrize("x", [33, 37])
@pytest.mark.parametrize("missing", ["VIN", "B", "GND"])
def test_reattach_different_pads_without_replacing_existing_routes(missing, x):
    req, patch = layout(x)
    if missing == "VIN":
        patch["tracks"].pop(0)
    elif missing == "B":
        patch["tracks"][1]["points"].pop()
    else:
        patch["tracks"].pop()
    patch["tracks"].reverse()
    original = deepcopy(patch)
    edit = power.revise(req, {"patch.json": canonical(patch)}, symptoms())
    assert edit.method == "bridge_open" and edit.candidate
    new = parse(edit.candidate["patch.json"])
    added = new["tracks"][-1]
    assert new == original | {"tracks": [*original["tracks"], added]}
    assert added["net"] == missing and len(added["points"]) in (2, 3)
    if missing == "VIN":
        # F.Cu can cross the existing B.Cu ground rail. B.Cu would short it.
        assert added["layer"] == "F.Cu"
    if missing in ("B", "GND"):
        assert [x, 18 if missing == "B" else 24] in added["points"]
    assert not copper._islands(list(copper._objects(req, new)), req["grid_mm"])
    assert edit.cost["added_mm"] + edit.cost["original_mm"] <= 80
    assert patch == original and len(edit.changes) == 1


def test_no_speculative_copper_when_diagnostic_disagrees_or_budget_exceeded():
    req, patch = layout()
    assert copper.bridge(req, patch)[0] is None
    patch["tracks"].pop()
    req["grid_mm"] = 2.5
    assert copper.bridge(req, patch)[0] is None
    req["grid_mm"] = 1.27
    patch["tracks"].pop(0)
    assert copper.bridge(req, patch)[0] is None
    raw = {"patch.json": canonical(patch)}
    assert power.revise(req, raw, symptoms(2)).candidate is None
    mixed = symptoms() | dict(issues=["drc", "opens"])
    assert power.revise(req, raw, mixed).reason == "unsupported_project_fault"
    assert power.revise(req, {"patch.json": b"{}"}, {}).reason == "requires_new_design"


def components():
    resistors = {"220R": 220, "390R": 390, "470R": 470, "820R": 820, "1k": 1000}
    capacitors = {"100n": 1e-7, "220n": 2.2e-7, "4.7u": 4.7e-6}
    catalogue = {
        k: dict(value_si=v, stock=100, cents=2) for k, v in (resistors | capacitors).items()
    }
    catalogue["J3"] = dict(stock=50, cents=2)
    return dict(
        source_ohm=4,
        existing={"bom": dict(R1="220R", R2="220R", C1="4.7u", C2="4.7u")},
        new_stock={"R3": ["390R", "470R", "820R", "1k"], "C3": list(capacitors)},
        lot=50,
        max_cents=20,
        catalogue=catalogue,
        tolerances={
            ref: 0.01 if ref.startswith("R") else 0.1
            for ref in ("R1", "R2", "R3", "C1", "C2", "C3")
        },
        events=[
            dict(
                key="overcurrent",
                start=5,
                level=5,
                width_us=0,
                sensor_ohm=100000,
                sensor_a=0,
                aux_ohm=1,
                aux_a=0,
                checks=[dict(signal="isupply", us=50, low=0, high=0.007)],
            ),
            dict(
                key="powerup",
                start=0,
                level=5,
                width_us=0,
                sensor_ohm=100000,
                sensor_a=0,
                aux_ohm=10000,
                aux_a=0,
                checks=[dict(signal="vaux", us=750, low=4.0, high=5.0)],
            ),
        ],
    )


@pytest.mark.parametrize("capacitor,changed", [("100n", 1), ("220n", 1), ("4.7u", 2)])
def test_public_windows_and_stock_drive_minimal_bom(capacitor, changed):
    req = components()
    _, patch = layout()
    patch["bom"]["C3"] = capacitor
    before = check(req, patch) | dict(electrical_scope="public_estimate", checks={"manifest": True})
    assert "overcurrent.isupply.50us" in before["issues"]
    edit = power.revise(req, {"patch.json": canonical(patch)}, before)
    assert edit.cost["changed_parts"] == changed and len(edit.changes) == changed
    candidate = parse(edit.candidate["patch.json"])
    assert candidate == patch | {"bom": candidate["bom"]}
    if changed == 1:
        assert candidate["bom"]["C3"] == capacitor
    assert check(req, candidate, steps=16)["status"] == "clean"
    assert edit.cost["reserve"] > 0


def test_part_search_obeys_tightened_constraints_and_fails_closed():
    req = components()
    _, patch = layout()
    req["catalogue"]["1k"]["stock"] = 0
    assert power.select(req, patch)[0]["R3"] == "820R"
    req["catalogue"]["820R"]["stock"] = 0
    assert power.select(req, patch)[0] is None
    req["events"][0]["checks"][0]["high"] = 0.016
    patch["bom"]["C3"] = "4.7u"
    choice, stats = power.select(req, patch)
    assert choice["R3"] == patch["bom"]["R3"] and stats["changed_parts"] == 1


def test_delta_refuses_hidden_placement_change_or_invented_log():
    from copperloop.repair.delta import verify

    req, patch = layout()
    patch["tracks"].pop()
    source = {"patch.json": canonical(patch)}
    edit = power.revise(req, source, symptoms())
    verify(source, edit.candidate, symptoms(), {}, edit)
    changed = parse(edit.candidate["patch.json"])
    changed["place"]["C3"][0] += 1
    with pytest.raises(ValueError, match="unexpected_route_edit"):
        verify(source, {"patch.json": canonical(changed)}, symptoms(), {}, edit)
    edit.changes[0]["path"] = "tracks[99]"
    with pytest.raises(ValueError, match="inconsistent_change_log"):
        verify(source, edit.candidate, symptoms(), {}, edit)


def test_retune_never_changes_tap_to_avoid_a_failed_electrical_probe():
    from copperloop.repair.delta import verify

    req = components()
    _, patch = layout()
    source = {"patch.json": canonical(patch)}
    before = check(req, patch) | dict(electrical_scope="public_estimate", checks={"manifest": True})
    edit = power.revise(req, source, before)
    verify(source, edit.candidate, before, {}, edit)
    changed = parse(edit.candidate["patch.json"])
    changed["netlist"]["R3"][0] = "A"
    with pytest.raises(ValueError, match="unexpected_part_edit"):
        verify(source, {"patch.json": canonical(changed)}, before, {}, edit)
