import asyncio
import copy
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from copperloop.blind.workorder import digest
from copperloop.docking.contract import pin
from copperloop.revision import core
from copperloop.servicebench import policy, runner
from copperloop.serviceplan import audit, participant, study, tools, view, workshop

FOLDER = Path("docs/evaluation/v86")


@pytest.fixture(scope="module")
def archive():
    return audit.load(FOLDER)


def test_frozen_results(archive):
    summary, grades, record = archive
    assert [summary["arms"][a]["passed"] for a in study.ARMS] == [2, 2, 7, 11, 12]
    assert not summary["different"] and summary["versions"] == 9
    assert summary["arms"] == summary["reverse"]
    assert summary["arms"]["feedback"]["previews"] == 11
    assert len(record["batches"]) == len(grades) == 2
    assert len(record["batches"][0]["sessions"]) == len(grades[0]) == 60
    result = grades[0]["B11-feedback"]
    assert not result["ok"] and result["contains_proof"] and result["review_required"]
    assert "换件之前" in view.render(*archive)
    assert core._read_record(FOLDER / "study.json")["driver"] == digest(
        Path("ci/serviceplan_native.py").read_bytes()
    )


def test_identical_first_proposals(archive):
    rows = archive[2]["batches"][0]["sessions"]
    for k in policy.SELECTED:
        base = rows[k + "-nominal"]["decision"]
        other = rows[k + "-feedback"]
        first = next(
            (t["args"] for t in other["ledger"] if t["name"] == "preview"), other["decision"]
        )
        assert pin(base) == pin(first)
        job = other["ledger"][0]["reply"]
        assert k not in str(job)
        assert set(job).isdisjoint({"solution", "project", "witness", "budget", "score", "task"})
        assert len(list(participant.generate(job))) == 777


@pytest.mark.parametrize(
    "field", ["wire", "receipt", "ledger", "decision", "environment", "source", "physics"]
)
def test_tamper(archive, field):
    _, _, data = archive
    sessions = data["batches"][0]["sessions"]
    record = copy.deepcopy(sessions["B05-feedback"])
    native = copy.deepcopy(data["native"])
    baseline, previous = runner.load(FOLDER.parent / "v85")
    ident = pin(record["handoff"])
    if field == "wire":
        record["transport"]["trace"]["received"][-1] += 1
    if field == "receipt":
        native[ident]["decision"]["parts"]["R31"] = 1000
    if field == "ledger":
        record["ledger"][1]["reply"]["margins"]["shed"] = 1
    if field == "decision":
        record["decision"] = {}
    if field == "environment":
        record["transport"]["environment"]["project"] = True
    if field == "source":
        native[ident]["index"]["bom.csv"] = "x"
    if field == "physics":
        native[ident]["native"][0]["opens"] = 1
    with pytest.raises(ValueError):
        audit.replay(record, "feedback", baseline["tasks"]["B05"], native, previous)


def test_budget_and_terminal():
    desk = workshop.Workshop(policy.order())
    with pytest.raises(ValueError):
        desk.ask("measure", {})
    desk.ask("brief", {})
    with pytest.raises(ValueError):
        desk.ask("brief", {})
    for _ in range(4):
        desk.ask("preview", dict(parts={"R35": 590}))
    with pytest.raises(ValueError):
        desk.ask("preview", dict(parts={"R35": 2490}))
    desk.ask("deliver", dict(parts={}))
    with pytest.raises(ValueError):
        desk.ask("deliver", dict(parts={}))


@pytest.mark.parametrize(
    "name,args",
    [
        ("deliver", {"parts": {"R30": 100.5}}),
        ("escalate", {"review": []}),
        ("preview", {"parts": {}}),
        ("deliver", {"parts": {"R32": 590}}),
        ("measure", {"extra": 1}),
    ],
)
def test_reject(name, args):
    shop = workshop.Workshop(policy.order())
    shop.ask("brief", {})
    with pytest.raises(ValueError):
        shop.ask(name, args)
    assert shop.decision is None


def test_stdio_review_receipt(tmp_path):
    task = runner.load(FOLDER.parent / "v85")[0]["tasks"]["B04"]
    base = {"file": b"original"}
    desk = tools.Desk(base, "B04", tmp_path)
    for op, params in (
        ("brief", {}),
        ("measure", {}),
        ("escalate", {"review": ["recover", "shed"]}),
    ):
        asyncio.run(desk.call_tool(op, params))
    result = tools.evaluate(base, tmp_path, "B04", task)
    assert result["result"]["ok"] and result["calls"] == 3 and not result["native_rerun"]
    with pytest.raises(ToolError):
        asyncio.run(desk.call_tool("measure", {}))
    with pytest.raises(ValueError):
        tools.evaluate(base, tmp_path, "B07", task)
    (tmp_path / "project").mkdir()
    with pytest.raises(ValueError):
        tools.evaluate(base, tmp_path, "B04", task)


def test_validate_repeated_population(archive):
    data = copy.deepcopy(archive[2])
    data["batches"][0]["sessions"].pop("B01-keep")
    with pytest.raises(ValueError, match="population"):
        audit.validate(FOLDER, data)


def test_failing_transport_keeps_denominator():
    session = dict(issue="timeout", transport={"issue": "timeout"}, ledger=[], elapsed_ms=130000)
    g = audit.replay(session, "corners", {}, {}, {})
    assert not g["ok"] and g["reason"] == "timeout"
