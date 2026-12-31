"""Exercise real MCP calls with synthetic provider traffic and historical controls."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from test_eval_preflight_evidence import make_view
from test_eval_preflight_evidence import preflight as preflight

from copperloop.evaluation import audit, gate20, isolated, matrix, turns
from copperloop.evaluation.circuits import Circuits
from copperloop.evaluation.coverage import coverage
from copperloop.rededa import RedEDA


def check_schema(data):
    folder = Path(audit.__file__).parent
    schema = json.loads((folder / "isolated.schema.json").read_bytes())
    base = json.loads((folder / "summary.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    registry = Registry().with_resource("summary.schema.json", Resource.from_contents(base))
    Draft202012Validator(schema, registry=registry).validate(data)


def successful(preflight, monkeypatch):
    root, cache, calls = preflight
    monkeypatch.setattr(RedEDA, "_resolve_api_key", lambda self: "dummy")
    assert asyncio.run(gate20.preflight(root, cache))
    receipt = gate20.verify(root, cache)
    assert len(calls) == 8
    return receipt


@pytest.mark.parametrize("code", [401, 403, 429, 502])
def test_live_gate_exclusions(preflight, monkeypatch, code):
    root, cache, calls = preflight
    post = httpx.Client.post

    def responder(self, url, **kwargs):
        if kwargs["json"]["model"] == matrix.CORE4[0]:
            return httpx.Response(code)
        return post(self, url, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", responder)
    monkeypatch.setattr(RedEDA, "_resolve_api_key", lambda self: "dummy")
    assert asyncio.run(gate20.preflight(root, cache)) is (code == 502)
    if code == 502:
        assert gate20.verify(root, cache)["admitted"] == list(matrix.CORE4[1:])
        assert len(calls) == 6
    else:
        assert not calls
        with pytest.raises(ValueError):
            gate20.verify(root, cache)


def test_stale_or_unverifiable_tool_trace(preflight, monkeypatch):
    receipt = successful(preflight, monkeypatch)
    root, cache, _ = preflight
    with monkeypatch.context() as patch:
        patch.setattr(gate20.time, "time", lambda: receipt["completed"] + 3600)
        with pytest.raises(ValueError):
            gate20.verify(root, cache)
    path = root / "2.json"
    row = json.loads(path.read_bytes())
    row["events"][1]["reply"] = {}
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        gate20.verify(root, cache)


def test_live_turn_limits(tmp_path):
    calls = []

    class Fake:
        def complete(self, history, *, max_tokens, timeout):
            calls.append((max_tokens, timeout))
            return dict(
                input_tokens=4000,
                output_tokens=20000,
                text='{"tool":"inspect_window","area":"both"}',
            )

    item = dict(arm="agent", regime="mcp")
    row = asyncio.run(turns.live_session(None, make_view(), item, tmp_path, Fake(), Circuits()))
    assert calls == [(20000, 360)]
    assert row["status"] == "budget_exhausted" and len(row["events"]) == 1


def test_partial_archive_consistency(preflight, monkeypatch):
    receipt = successful(preflight, monkeypatch)
    data = json.loads(Path("docs/evaluation/controls.json").read_bytes())
    controls = data["rows"]
    plan = gate20.design(list(data["plan"]["tasks"]))

    async def run_one(i, item, circuits):
        if item["provider"] == "local":
            return controls[i - 1]
        return dict(
            **item,
            status="runtime_error",
            runtime="RedEDA request failed with HTTP 502",
            input_tokens=0,
            output_tokens=0,
            submissions=0,
            attempts=[],
            events=[],
            elapsed_s=1.0,
            transport=[dict(model=item["model"], http=502, reported=[], stop="-")],
        )

    result = asyncio.run(isolated.dispatch(plan, receipt["admitted"], 4, run_one))
    data.pop("statistics")
    data.update(plan=plan, admission=receipt, coverage=coverage(plan, result["rows"]), **result)
    assert data["coverage"]["overview"]["remaining"] == 140
    audit.validate(data)
    check_schema(data)
    for mutation in ("journal", "transport", "admission", "coverage", "stopped", "model"):
        bad = json.loads(json.dumps(data))
        if mutation == "journal":
            bad["journal"].reverse()
        elif mutation == "transport":
            bad["rows"][-1]["transport"][0]["http"] = 200
        elif mutation == "admission":
            bad["admission"]["results"][0]["steps"] = []
        elif mutation == "coverage":
            bad["coverage"]["overview"]["observed"] += 1
        elif mutation == "model":
            bad["rows"].reverse()
        else:
            bad["stopped"] = {}
        with pytest.raises(ValueError):
            audit.validate(bad)


def test_archived_20k_cost_and_coverage(monkeypatch, tmp_path):
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("unexpected web profile lookup"))
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **k: pytest.fail("paid request"))
    data = audit.read_archive(Path("docs/evaluation/v092/summary.json"))
    check_schema(data)
    assert data["admission"]["admitted"] == list(matrix.CORE4)
    assert data["global_reason"] is None
    assert set(data["stopped"]) == set(matrix.CORE4)
    assert data["coverage"]["overview"]["eligible_sessions"] == 12
    assert data["coverage"]["overview"]["remaining"] == 108
    assert all(not lane["complete_tasks"] for lane in data["coverage"]["models"])
    live = [r for r in data["rows"] if r["provider"] != "local"]
    assert len(live) == 36
    assert sum(r["status"] == "passed" for r in live) == 26
    logs = [log for r in live for log in r["transport"]]
    assert len(logs) == 75
    assert sum(log["reported"][1] for log in logs) == 481181
    assert sum(r["output_tokens"] for r in live) == 281181
    for r in live:
        if r["status"] == "runtime_error":
            assert r["task"] == "H2" and not r["attempts"]
            assert r["transport"][-1]["stop"] == "max_tokens"
            assert r["transport"][-1]["reported"][1] == 20000
    h2 = [r for r in live if r["task"] == "H2" and r["attempts"]]
    assert len(h2) == 2 and h2[0]["attempts"] == h2[1]["attempts"]
    assert {r["arm"] for r in h2} == {"agent", "hybrid"}
    dest = tmp_path / "report.html"
    audit.report(data, dest)
    assert "未计入失败" in dest.read_text(encoding="utf-8")
