"""Counterexamples and fault accounting for fixed-artifact diagnosis."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.dockdiag import electrical as e
from copperloop.dockdiag import evidence, runner, transient
from copperloop.docking import contract
from copperloop.lineage.runtime import ORIGIN

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v73"


@pytest.fixture
def study():
    return evidence.load(ROOT)


def test_paths_driver_matches_registered_pair(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[2]))
    from ci import pcba_dock_paths as driver

    policy = evidence.pinned(ROOT)
    assert contract.pin(driver.protocol()) == evidence.POLICY
    assert not driver.settings("default")
    assert len(driver.settings("scratch")) == 8
    for k, v in policy["settings"]["scratch"].items():
        assert k in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")
        assert v == "/tmp" or v.startswith("/tmp/")
    assert policy["order"][0] == "default-noop" and policy["order"][-1] == "scratch-independent"


def test_analog_cases(study):
    p, data = study
    assert data["driver"] == evidence.digest((ROOT.parents[2] / "ci/dock_step.py").read_bytes())
    assert data["spice"]["image"] == ORIGIN
    surge = evidence.physical(data["spice"], p)
    assert (surge["count"], surge["within"]) == (216, 168)
    assert not surge["different"] and not surge["outliers"]
    assert surge["max_step_uv"] <= 100 and surge["max_error_uv"] <= 100
    assert len(e.clock()["cases"]) == 8 and e.clock()["missed_phases_1us"] == {"128": 0, "1024": 3}
    assert len(e.margin()) == 20
    assert [x["sufficient"] for x in e.margin()[-5:]] == [True, True, True, False, False]
    groups = surge["groups"]
    assert [x["within"] for x in groups] == [12, 24, 36, 24, 36, 36]
    assert groups[1]["critical"] == pytest.approx(10.083277)


def test_physics():
    a = e.crossing(3650, 550, 65, 25, 250, 50, 10)
    b = e.crossing(3650, 550, 65, 25, 250, 50, 20)
    c = e.crossing(3650, 550, 65, 25, 250, 25, 10)
    assert a["within"] and not b["within"] and not c["within"]
    assert b["end_mv"] == c["end_mv"] < 3135 < a["end_mv"]
    assert (a["end_mv"] - b["end_mv"]) == pytest.approx(225 * 10 / 33.5)
    assert e.crossing(4200, 200, 65, 250, 25, 25, 20)["end_mv"] > 3465
    for values in (
        (3500, 550, 65, 25, 250, 50, 10),
        (3650, 550, 65, 25, 25, 50, 10),
        (3650, 550, 65, 25, 250, 0, 10),
    ):
        with pytest.raises(ValueError):
            e.crossing(*values)
    with pytest.raises(ValueError):
        transient.deck(1)


def test_bad_solver_data(study):
    p, data = study
    source = data["spice"]
    bad = deepcopy(source)
    key = next(iter(bad["measured"]["10"]))
    bad["measured"]["10"][key] = 4_000_000
    rechecked = evidence.physical(bad, p)
    assert rechecked["different"] and rechecked["outliers"]
    for change in ("image", "binding", "engine", "decks"):
        with pytest.raises(ValueError):
            evidence.physical(source | {change: "changed"}, p)
    for v in (True, 1.25, None, -1, 0):
        bad["measured"]["10"][key] = v
        with pytest.raises(ValueError):
            evidence.physical(bad, p)
    del bad["measured"]["10"][key]
    with pytest.raises(ValueError):
        evidence.physical(bad, p)


def test_observed_zero_and_non_result(study):
    policy, data = study
    raw = deepcopy(data["paths"])
    record = raw["runs"][-1]
    record.update(reward=0.0, pair=[0, 0], hints=[])
    change = evidence.analyze(raw, policy)
    assert change["comparable"] and change["complete"] == 6 and change["delta"] == -0.29
    record.pop("pair")
    record.pop("hints")
    record.update(status="timeout", phase="verifier", reward=None)
    missing = evidence.analyze(raw, policy)
    assert missing["complete"] == 5 and missing["delta"] is None and not missing["comparable"]
    record["reward"] = 0
    with pytest.raises(ValueError):
        evidence.analyze(raw, policy)


def test_no_reclassification(study):
    policy, data = study
    changes = deepcopy(data["paths"])
    changes["runs"][0].update(reward=0.2, pair=[0.2, 0.2])
    summary = evidence.analyze(changes, policy)
    assert not summary["comparable"] and summary["delta"] is None
    assert summary["by_mode"]["default"]["score"] == 0.29


@pytest.mark.parametrize(
    "field", ["new_hint", "swap", "drop", "stale", "rebind", "timing", "identity", "score"]
)
def test_tamper(field, study):
    policy, data = study
    raw = deepcopy(data["paths"])
    if field == "new_hint":
        raw["runs"][0]["hints"] = ["unfiltered text"]
    if field == "swap":
        raw["runs"].reverse()
    if field == "drop":
        raw["runs"].pop()
    if field == "stale":
        raw["tools"][0] = "8.0"
    if field == "rebind":
        raw["policy"] = "x"
    if field == "timing":
        raw["runs"][0]["elapsed_ms"] = False
    if field == "identity":
        raw["runs"][0]["task"] = "wrong"
    if field == "score":
        raw["runs"][0]["pair"][0] = 0.25
    with pytest.raises(ValueError):
        evidence.analyze(raw, policy)


def test_cli_selected_point():
    case = runner.run(
        SimpleNamespace(
            action="clock", archive=ROOT, stable_us=2350, phases=1024, slower_percent=10
        )
    )
    assert not case["bound"]["guaranteed"] and case["sample"]["missed_phases"] > 0
    point = runner.run(
        SimpleNamespace(
            action="step",
            archive=ROOT,
            source=3650,
            cable=550,
            temp=65,
            falling=False,
            pct=50,
            delay=10,
        )
    )
    assert point["within"] and not point["disagreement"]


def test_locked_user_observations(study):
    from copperloop.dockdiag.dashboard import render

    p, data = study
    result = evidence.analyze(data["paths"], p)
    assert result["delta"] == 0 and result["complete"] == 6 and result["comparable"]
    group = result["by_mode"]
    assert group["default"]["hints"] == ["read-only file system", "no such file"]
    assert not group["scratch"]["hints"]
    assert group["scratch"]["score"] == 0.29
    html = render(data)
    assert html.count('"limit_us"') == 216 and "https:" not in html
