from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.fieldrepair import runner as r
from copperloop.fieldrepair import service

FOLDER = Path("docs/evaluation/v102")


@pytest.fixture(scope="module")
def archive():
    return r.load(FOLDER)


def test_ledger(archive):
    p, meta, sessions = archive
    assert meta["driver"] == r.digest(Path("ci/fieldrepair.py").read_bytes())
    outcome = r.check(FOLDER)
    assert outcome["calls"] == 918 and outcome["repeated"] == 24
    assert len(outcome["projects"]) == 9
    examples = r.explain.examples(p, sessions, outcome)
    case = next(v for v in examples if v["key"] == "B05.512")
    left, right = [case["methods"][arm] for arm in ("screen8", "reuse8")]
    assert left["status"] == "unresolved" and len(left["steps"]) == 28 and left["hash"] is None
    assert right["status"] == "repaired" and len(right["steps"]) == 27 and min(right["final"]) >= 0
    assert left["steps"][11] == right["steps"][9]
    assert sum(a != b for a, b in zip(case["initial"], right["output"], strict=True)) == 3
    assert sum(a != b for a, b in zip(service.cases.hub.FITTED, right["output"], strict=True)) == 2
    assert outcome["reports"][0]["B11.000-screen8"]["status"] == "no_solution"
    assert outcome["reports"][0]["B10.000-screen8"]["status"] == "unresolved"


@pytest.mark.parametrize(
    "bad",
    ("negative", "wrong_arm", "extra", "failed", "timeout", "query", "identity", "order", "wire"),
)
def test_changed_trace(archive, bad):
    p, _, sessions = archive
    case = p["inputs"]["L118"]["case"]
    row = deepcopy(sessions[0]["L118-reuse8"])
    arm = "reuse8"
    if bad == "negative":
        row["elapsed_ms"] = -1
    if bad == "wrong_arm":
        arm = "screen8"
    if bad == "extra":
        row["ledger"].append({})
    if bad == "failed":
        row["ledger"][1]["reply"]["margins"][1] += 1
    if bad == "timeout":
        row["transport"] = {"issue": "timeout", "trace": {}}
    if bad == "query":
        row["transport"]["queries"][1]["size"] += 1
    if bad == "identity":
        row["transport"]["environment"]["package"] = True
    if bad == "order":
        row["ledger"].reverse()
    if bad == "wire":
        row["transport"]["trace"]["sent"][0] += 1
    with pytest.raises(ValueError):
        r.audit.exchange(row, case, arm)


@pytest.mark.parametrize("value", ([1] * 6, [False] * 6, [1, 2, 3], [8] * 6))
def test_no_unauthorized_parts(archive, value):
    service_ = service.Bench(archive[0]["inputs"]["B01.000"]["case"])
    service_.ask("order", {})
    with pytest.raises(ValueError):
        service_.ask("test", dict(levels=value, point=[0] * 9))
    assert not service_.observed


def test_measured_only(archive):
    office = service.Bench(archive[0]["inputs"]["B03.022"]["case"])
    initial = office.ask("order", {})["start"]
    with pytest.raises(ValueError):
        office.ask("submit", dict(levels=initial))
    with pytest.raises(ValueError):
        office.ask("test", dict(levels=initial, point=[1] * 9))
    office.ask("test", dict(levels=initial, point=[0] * 9))
    with pytest.raises(ValueError):
        office.ask("test", dict(levels=initial, point=[0] * 9))
    office.ask("test", dict(levels=initial, point=[-1, 1, -1, 1, 1, -1, -1, -1, -1]))
    with pytest.raises(ValueError):
        office.ask("submit", dict(levels=initial))
    office.ask("review", {"review": True})
    with pytest.raises(ValueError):
        office.ask("order", {})
