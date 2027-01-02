"""The examiner's projection is a one-way, explicitly bounded interface."""

import json
from pathlib import Path

import pytest

from copperloop.disclosure.reduce import TOPICS, project

UNKNOWN = dict.fromkeys(TOPICS, "unknown")


def test_categories():
    data = dict(
        summary={"power": True, "temperature": False},
        checks=[
            dict(name="current sense", status="passed"),
            dict(id="drc", ok=True),
            dict(key="BOM", success=False),
            dict(category="assembly", passed=False),
            dict(name="host-interface", status="pass"),
            dict(category="Latency", status="failed"),
        ],
    )
    assert project(json.dumps(data)) == UNKNOWN | dict(
        voltage="pass",
        thermal="fail",
        current="pass",
        fabrication="pass",
        assembly="fail",
        interface="pass",
        timing="fail",
    )


@pytest.mark.parametrize(
    "value",
    [
        {"delivery": 1},
        {"checks": {"timing": {"score": 0.0}}},
        {"thermal": {"passed": True, "status": "fail"}},
        {"passed": "current", "result": "pass"},
        {"voltage": "all checks passed"},
        {"current": True, "sensing": False},
        {"measured_voltage": True},
        {"checks": [dict(id="drc", category="mechanical", passed=True)]},
        {"parts": [True]},
        {"ratings": "false"},
        {"power": None},
        {"latency": 0},
        {"voltage": {"passed": 0.5}},
    ],
)
def test_unrecognized(value):
    assert project(json.dumps(value)) == UNKNOWN


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from ci import pcba_disclosure

    return pcba_disclosure


def test_sanitize(driver):
    with pytest.raises(ValueError):
        project('{"pass":false,"pass":true}')
    score = b"[0.5,0.5]"
    for ending in (b"", b"\n"):
        assert driver.sanitize(score + b"\n" + json.dumps(UNKNOWN).encode() + ending) == (
            score,
            UNKNOWN,
        )
    for payload in (
        UNKNOWN | {"raw": "pass"},
        UNKNOWN | {"voltage": 1},
        {},
        UNKNOWN | {"timing": "partial"},
    ):
        with pytest.raises((RuntimeError, ValueError)):
            driver.sanitize(score + b"\n" + json.dumps(payload).encode())


def test_redaction_postprocess(tmp_path, driver):
    root = tmp_path / "data"
    root.mkdir()
    (root / "reward.txt").write_text("0.3")
    (root / "result.json").write_text(
        json.dumps(dict(reward=0.3, details="private", gates={"power": True}))
    )
    import subprocess
    import sys

    body = driver.VERIFIER.split("<<'CHECK'\n")[1].removesuffix("CHECK\n")
    code = body.replace("/logs/verifier", str(root)).replace("/tmp/test.log", str(root / "missing"))
    output = subprocess.check_output([sys.executable, "-IB", "-", "0"], input=code.encode())
    assert driver.sanitize(output) == (b"[0.3, 0.3]", UNKNOWN | {"voltage": "pass"})


def packet():
    from copperloop.disclosure import audit
    from copperloop.docking.archive import TOOLS

    return dict(
        tools=TOOLS,
        policy=audit.POLICY,
        runs=[
            dict(
                key=k,
                states=None if i < 2 else UNKNOWN.copy(),
                status="scored",
                elapsed_ms=1,
                pair=[v, v],
                reward=v,
                hints=[],
            )
            for i, (k, v) in enumerate(zip(audit.ORDER, [0.0, 1.0, 0.29, 0.29], strict=True))
        ],
    )


def test_compare_overlapping_observations():
    from copperloop.disclosure import audit

    data = packet()
    data["runs"][2]["states"].update(thermal="pass", assembly="fail")
    data["runs"][3]["states"].update(thermal="fail")
    assert audit.assess(data, [])["changed"] == ["thermal"]
    data["runs"][0].update(pair=[0.2, 0.2], reward=0.2)
    result = audit.assess(data, [])
    assert result["changed"] == [] and not result["replicated"]


@pytest.mark.parametrize(
    "index,change",
    [
        (0, dict(states=UNKNOWN)),
        (1, dict(states=UNKNOWN)),
        (0, dict(pair=[0, 1])),
        (3, dict(states={})),
        (3, dict(hints=["raw"])),
        (2, dict(states=UNKNOWN | {"thermal": False})),
        (3, dict(status="ok")),
    ],
)
def test_reject_excess(index, change):
    from copperloop.disclosure import audit

    data = packet()
    data["runs"][index].update(change)
    with pytest.raises(ValueError):
        audit.assess(data, [])


def test_no_imputation():
    from copperloop.disclosure import audit

    data = packet()
    for i, phase, kind in ((1, "prepare", "unscored"), (2, "verifier", "timeout")):
        data["runs"][i] = dict(
            key=audit.ORDER[i], states=None, elapsed_ms=8, reward=None, phase=phase, status=kind
        )
    result = audit.assess(data, [])
    assert result["counts"] == {"scored": 2, "timeout": 1, "unscored": 1}
    assert result["explicit"] == {"modified": 0}


def test_archived_trial(driver):
    from copperloop.disclosure import audit

    assert driver.plan() == audit.lock(driver.FOLDER)
    data = audit.read(driver.FOLDER)["summary"]
    assert data["replicated"] and data["explicit"] == {"original": 0, "modified": 0}
    assert data["paired"] == []
