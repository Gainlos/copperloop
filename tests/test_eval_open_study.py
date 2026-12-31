"""Protocol isolation and real in-memory MCP queries without network calls."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from shapely import LineString, Point

from copperloop.cli import main
from copperloop.evaluation import audit, gate20, matrix, open_map, open_study
from copperloop.evaluation.circuits import Circuits
from copperloop.evaluation.session import compact

DOC = Path("docs/evaluation/v093")


def test_open_plan_keeps_archived_splits_and_no_paid_by_default(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected provider access")

    monkeypatch.setattr(matrix, "catalog", forbidden)
    monkeypatch.setattr(httpx.Client, "post", forbidden)
    for live, n in [(False, 12), (True, 156)]:
        root = tmp_path / str(live)
        assert (
            main(
                ["eval", "plan", "--profile", "open", "--out", str(root)]
                + (["--live"] if live else [])
            )
            == 0
        )
        plan = json.loads((root / "plan.json").read_bytes())
        assert plan["protocol"] == "copperloop-eval-0.9.3"
        assert len(list(matrix.schedule(plan))) == n
        assert {x["split"] for x in plan["tasks"].values()} == {"development"}
        assert "open_map.py" in plan["source"]
    assert matrix.registry()["H2"]["spec"]["split"] == "holdout"
    assert gate20.design(["H2"])["tasks"]["H2"]["split"] == "holdout"
    assert main(["eval", "preflight", "--profile", "open", "--out", str(tmp_path / "check")]) != 0
    assert main(["eval", "run", "--profile", "open", "--live", "--out", str(tmp_path / "run")]) != 0


def test_frozen_map_and_controls(monkeypatch):
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("provider access"))
    data = audit.read_archive(DOC / "controls.json")
    assert len(data["rows"]) == 12
    old = json.loads(Path("docs/evaluation/controls.json").read_bytes())
    for row, historical in zip(data["rows"], old["rows"], strict=True):
        assert row["attempts"] == historical["attempts"]
        if row["regime"] == "mcp":
            assert row["events"][0]["reply"]["blocked"] == data["views"][row["task"]]["blocked"]
    view = data["views"]["H2"]
    assert view["brief"]["blocked_rule"] == open_map.RULE
    index = open_map.BlockedMap(view["blocked"])
    assert not index.contains(Point(view["brief"]["ends"][0]))
    assert index.interior_length(LineString([(139.25, 79.5875), (139.25, 78.85)])) == 0
    view["blocked"] = old["views"]["H2"]["blocked"]
    with pytest.raises(ValueError, match="map digest"):
        audit.validate(data)


@pytest.mark.parametrize("regime", ["direct", "mcp"])
def test_open_hybrid_agent_observes_same_maps_and_suggestion(regime, tmp_path, monkeypatch):
    data = json.loads((DOC / "controls.json").read_bytes())
    view = data["views"]["H2"]
    control = next(r for r in data["rows"] if r["task"] == "H2" and r["arm"] == "solver")
    expected = control["attempts"][0]
    calls = []

    class Mock:
        def complete(self, messages, *, max_tokens, timeout):
            assert (max_tokens, timeout) == (20000, 360)
            calls.append(messages[-1]["content"])
            if len(messages) == 1:
                assert open_map.RULE in messages[0]["content"]
                assert (compact(view["blocked"]) in messages[0]["content"]) == (regime == "direct")
                if regime == "mcp":
                    return dict(
                        text='{"tool":"inspect_window","area":"both"}',
                        input_tokens=1,
                        output_tokens=2,
                    )
            if len(calls) == (2 if regime == "mcp" else 1):
                assert compact(view["blocked"]) in calls[-1]
                return dict(text='{"tool":"propose_route"}', input_tokens=1, output_tokens=2)
            reply = json.loads(calls[-1])
            if "outcome" in reply:
                assert reply["outcome"] == "projection"
                reply = json.loads(calls[-2])
            waypoints = reply["waypoints"]
            assert waypoints == expected["points"][1:-1]
            return dict(
                text=compact(dict(tool="submit", waypoints=waypoints)),
                input_tokens=1,
                output_tokens=2,
            )

    monkeypatch.setattr(open_study, "submit", lambda board, points, path: expected)
    item = dict(arm="hybrid", regime=regime)
    row = asyncio.run(open_study.session(None, view, item, tmp_path, Mock(), Circuits()))
    assert row["submissions"] == 2
    assert row["status"] == "budget_exhausted"
    audit.check_row(row, view, matrix.registry()["H2"]["spec"], open_map.solve(view))


def test_open_live_dispatch_reuses_transport_gate_and_isolates_errors(monkeypatch, tmp_path):
    """No provider access. Exercise the actual CLI, MCP controls, journal and renderer."""
    from types import SimpleNamespace

    archive = json.loads((DOC / "controls.json").read_bytes())
    preflight = json.loads((DOC.parent / "v092/summary.json").read_bytes())["admission"]
    spec = matrix.registry()["H2"]["spec"]
    calls = []

    def verify(path, cache):
        assert path == tmp_path / "preflight"
        return preflight

    def post(self, url, **kwargs):
        payload = kwargs["json"]
        assert payload["max_tokens"] == 20000 and "output_config" not in payload
        assert open_map.RULE in payload["messages"][0]["content"]
        calls.append(payload["model"])
        return httpx.Response(502)

    def submit(board, pts, path):
        return next(
            r["attempts"][0]
            for r in archive["rows"]
            if r["task"] == "H2" and r["attempts"][0]["points"][1:-1] == pts
        )

    monkeypatch.setattr(open_study, "prepare", lambda *a: SimpleNamespace(spec=spec))
    monkeypatch.setattr(open_study, "submit", submit)
    monkeypatch.setattr(open_study, "kicad_version", lambda: archive["kicad"])
    monkeypatch.setattr(open_map, "public", lambda board: archive["views"]["H2"])
    monkeypatch.setattr(gate20, "verify", verify)
    monkeypatch.setattr(open_study.RedEDA, "_resolve_api_key", lambda self: "dummy")
    monkeypatch.setattr(httpx.Client, "post", post)
    out = tmp_path / "study"
    args = [
        "eval",
        "run",
        "--case",
        "H2",
        "--live",
        "--profile",
        "open",
        "--preflight",
        str(tmp_path / "preflight"),
        "--out",
        str(out),
    ]
    assert main(args) == 1
    data = audit.read_archive(out / "summary.json")
    assert set(data["stopped"]) == set(matrix.CORE4)
    assert data["coverage"]["overview"]["remaining"] == 44
    assert (out / "report.html").is_file()
    assert main(args) != 0
    assert sorted(calls) == sorted(matrix.CORE4)
