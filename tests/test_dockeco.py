"""Catalogue admission, derating, recommendation and independent artefact checks."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.dockdiag import evidence, transient
from copperloop.dockeco import archive, bias, choose, storage
from copperloop.docking import contract

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v74"


def part(name, uf, tolerance=10):
    return dict(
        mpn=name,
        primary_param=f"{uf} uF",
        secondary_param=f"±{tolerance}%",
        notes_objective="",
        footprint=choose.PAD,
        family="MLCC",
        pin_map='{"1":"T1","2":"T2"}',
        height_mm="1.8",
        v_max="6.3",
    )


def candidates():
    return [
        part(choose.CURRENT, 22),
        part(choose.LOCAL, 1) | dict(footprint="small"),
        part("large", 100, 20),
        part("mid", 47, 20),
    ]


def test_tradeoff():
    rows = candidates()
    a = choose.select(rows)
    assert a["metrics"]["nominal_pf"] == 145000000
    assert a["metrics"]["high_pf"] == 169500000
    assert a["replacement"] == {"C2": "large"}
    assert a["summary"]["histogram"]["1"] == 1
    assert a == choose.select(list(reversed(rows)))
    assert choose.select(rows[:2])["action"] == "defer"
    assert len(choose.select(rows[:2] + rows[3:])["replacement"]) == 3
    assert choose.select(rows + [part("secondary", 120, 20)])["replacement"] == {"C2": "secondary"}
    with pytest.raises(ValueError):
        choose.select(rows + rows[:1])


def test_unit_scales():
    ref = part("A", 22)
    for text, expected in (
        ("22 µF nominal", 22000000),
        ("C=1.8e-10 F", 180),
        ("C=0.0001 F", 100000000),
    ):
        assert choose.part(ref | dict(primary_param=text))["pf"] == expected
    assert choose.part(ref | dict(pin_map='{"1":"1","2":"2"}')) == choose.part(ref)


@pytest.mark.parametrize(
    "bad",
    [
        {"primary_param": "nan"},
        {"primary_param": "C=2e200 F"},
        {"height_mm": "1.9"},
        {"v_max": "4.19"},
        {"secondary_param": "typical"},
        {"mpn": ".."},
        {"family": "Tantalum"},
        {"pin_map": '{"2":"1","1":"2"}'},
        {"notes_objective": "±2%"},
        {"footprint": "SOT-23"},
        {"v_max": "-4"},
        {"primary_param": "0 uF"},
    ],
)
def test_filters(bad):
    rows = candidates()
    rows[2].update(bad)
    assert choose.select(rows[:3])["action"] == "defer"


def test_only_charge_changes():
    assert storage.deck(10, 67) == transient.deck(10)
    src = transient.deck(50).decode().splitlines()
    after = storage.deck(50, 145).decode().splitlines()
    diff = [b for a, b in zip(src, after, strict=True) if a != b]
    assert len(diff) == 12 and all(v.startswith("Cbulk") for v in diff)


def test_preflight(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[2]))
    from ci import pcba_dock_eco as driver

    policy, base, stamp = archive.pinned(ROOT)
    assert contract.pin(driver.protocol(policy["build"], policy["spice"])) == archive.POLICY
    rev = policy["build"]["selection"]
    assert rev["summary"]["combinations"] == 4495 and rev["summary"]["feasible"] == 55
    assert policy["build"]["checks"] == base["checks"]
    assert len(stamp) == 64
    results = storage.report(rev, policy["spice"])
    assert results["gained"] == 36 and results["lost"] == 0 and results["after"] == 204
    assert results["required_uf"] == pytest.approx(33.22333)
    assert results["c2_percent_if_rest_at_quarter"] == pytest.approx(21.97333)
    for series in ("50", "10"):
        altered = deepcopy(policy["spice"])
        altered["measured"][series]["v25a25c25t5"] += 5000
        with pytest.raises(ValueError):
            storage.report(rev, altered)


def test_reject_grade_drift():
    policy, _, stamp = archive.pinned(ROOT)
    diag = evidence.pinned(ROOT.parent / "v73")
    runs = [
        dict(key=k, elapsed_ms=1, status="scored", reward=v, pair=[v, v], hints=[])
        for k, v in zip(policy["orders"][0], (0.0, 1.0, 0.4, 0.3), strict=True)
    ]
    row = dict(
        policy=archive.POLICY,
        batch=1,
        runs=runs,
        tools=archive.previous.TOOLS,
        inspection=dict(
            note_removed=True,
            copper_sha256=stamp,
            passed=True,
            changes={"C2": dict(before=choose.CURRENT, after="CL31A107MQHNNNE")},
        ),
    )
    assert archive.compare_one(row, policy, stamp, diag)["delta"] == -0.1
    row["runs"][1].update(reward=0.6, pair=[0.6, 0.6])
    assert archive.compare_one(row, policy, stamp, diag)["delta"] is None
    row["runs"][2] = dict(
        key="original", elapsed_ms=5, status="timeout", reward=None, phase="verifier"
    )
    assert archive.compare_one(row, policy, stamp, diag)["observed"] == 3
    row["runs"].reverse()
    with pytest.raises(ValueError):
        archive.compare_one(row, policy, stamp, diag)


def example(points):
    part = next(iter(bias.TYPES))
    data = [
        dict(
            graphType="DCBias",
            degC=25,
            dsDcFre=120,
            dsDcSign=0.5,
            chartList=[dict(asixYOption="DeltaC", data=[dict(x=x, y=y) for x, y in points])],
        )
    ]
    return bias.extract(part, part + ' "selectPartsList": ' + json.dumps(data))


def test_public_graph():
    assert example([(0, 0), (4, -40), (3, -30)])["pct"] == [-31.35, -33, -34.65]
    for pts in (
        [(0, 0), (4, -40), (4, -50)],
        [(0, 0), (1, -10), (2, -20)],
        [(0, 0), (4, float("nan")), (5, 0)],
    ):
        with pytest.raises(ValueError):
            example(pts)


def test_archived_intervention_and_view():
    from copperloop.dockeco import dashboard

    policy, _, _ = archive.pinned(ROOT)
    data = archive.load(ROOT)
    assert [t["delta"] for t in data["summary"]["trials"]] == [0.0, 0.0]
    assert all(t["observed"] == 4 and t["calibrated"] for t in data["summary"]["trials"])
    html = dashboard.render(policy, data)
    assert all(s in html for s in ("原版先测", "改版先测", "204 / 216", "74.158989", "62.26973"))
    assert html.count("<td>0.29</td>") == 4
