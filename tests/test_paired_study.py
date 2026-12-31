"""Public paired protocol, tamper rejection and offline live-path integration."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from jsonschema import Draft202012Validator

from copperloop.cli import main
from copperloop.evaluation import audit, comparison, gate20, matrix
from copperloop.evaluation.circuits import Circuits
from copperloop.evaluation.comparison_audit import validate_row
from copperloop.evaluation.open_study import input_hashes
from copperloop.evaluation.registry import registry

DOC = Path(__file__).parents[1] / "docs/evaluation/v1"


def controls():
    return json.loads((DOC / "controls.json").read_bytes())


def test_stable_schema_and_check(capsys):
    assert main(["eval", "schema"]) == 0
    schema = json.loads(capsys.readouterr().out)
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(controls())
    assert main(["eval", "check", str(DOC / "controls.json")]) == 0
    counts = json.loads(capsys.readouterr().out)
    assert counts == controls()["coverage"]
    assert counts["overview"]["observed"] == 36
    assert counts["overview"]["passed"] == 23
    assert all(p["complete"] and p["matched"] == 1 for p in counts["pairs"])


def test_paired_cli_fails_closed(tmp_path):
    root = tmp_path / "plan"
    args = ["--profile", "paired", "--case", "H2", "--out", str(root)]
    assert main(["eval", "plan", *args, "--live"]) == 0
    plan = json.loads((root / "plan.json").read_bytes())
    live = [r for r in matrix.schedule(plan) if r["provider"] != "local"]
    assert len(live) == 48 and {r["arm"] for r in live} == {"agent"}
    assert plan["tasks"]["H2"]["split"] == "development"
    assert main(["eval", "run", *args, "--live"]) == 2
    assert main(["eval", "run", *args, "--resume"]) == 2
    assert main(["eval", "plan", *args, "--live", "--calibrated"]) == 2
    assert main(["eval", "preflight", "--profile", "paired", "--out", str(root)]) == 2
    assert not (root / "engine.json").exists()


def test_h2_geometry_search_interaction():
    rows = [r for r in controls()["rows"] if r["task"] == "H2"]
    assert all(r["status"] != "passed" for r in rows if r["arm"] != "grid")
    grid = {r["regime"]: r for r in rows if r["arm"] == "grid"}
    assert grid["legacy"]["attempts"][0]["metrics"]["gap_mm"] == 0.48
    for mode in ("open", "mcp", "region"):
        trial = grid[mode]["attempts"][0]
        assert trial == grid["open"]["attempts"][0]
        assert trial["passed"] and trial["metrics"]["gap_mm"] == 0
    assert grid["region"]["map_chars"] < grid["mcp"]["map_chars"]
    assert grid["region"]["events"][0]["tool"] == "inspect_region"


@pytest.mark.parametrize(
    "target", ["plan", "map", "action", "reply", "chars", "journal", "counts", "grade", "unknown"]
)
def test_audit_rejects_changes(target):
    data = controls()
    row = data["rows"][-1]
    if target == "plan":
        data["plan"]["limits"]["actions"] = 5
    elif target == "map":
        data["views"]["H2"]["open"]["brief"]["width_mm"] = 0.5
        data["input_sha256"] = input_hashes(data["views"])
    elif target == "action":
        row["events"][0]["args"]["bounds"][0] += 0.01
    elif target == "reply":
        row["events"][0]["reply"]["reference"] = []
    elif target == "chars":
        row["map_chars"] -= 1
    elif target == "journal":
        data["journal"][1] = 1
    elif target == "counts":
        data["coverage"]["pairs"][0]["wins"] += 1
    elif target == "grade":
        row["attempts"][0]["metrics"]["bends"] = 9
    else:
        row["raw_provider_body"] = "should never be included"
    with pytest.raises(ValueError):
        audit.validate(data)


def test_replan_from_partial_query_uses_only_last_window(monkeypatch, tmp_path):
    data = controls()
    view = data["views"]["H2"]["open"]
    spec = registry()["H2"]["spec"]
    expected = data["rows"][-1]["attempts"][0]

    class Client:
        def complete(self, history, **kwargs):
            if len(history) == 1:
                assert '"reference":' not in history[0]["content"]
                action = dict(tool="inspect_region", bounds=spec["window"])
            elif len(history) == 3:
                assert json.loads(history[-1]["content"])["blocked"] == view["blocked"]
                action = dict(tool="propose_route")
            else:
                action = dict(tool="submit", **json.loads(history[-1]["content"]))
            return dict(text=json.dumps(action), input_tokens=101, output_tokens=11)

    monkeypatch.setattr(comparison, "submit", lambda *a: expected)
    item = dict(arm="hybrid", regime="region", provider="mock")
    row = asyncio.run(comparison.session(None, view, item, tmp_path, Client(), Circuits()))
    assert row["status"] == "passed" and row["submissions"] == 1
    row["transport"] = [dict(reported=[101, 11])] * 3
    validate_row(row, view, spec)


def test_capped_responses_keep_cost_and_stop_lanes(monkeypatch, tmp_path):
    """Use real CLI and in-memory MCP with mocked HTTP and native grade fixtures."""
    data = controls()
    preflight = json.loads((DOC.parent / "v092/summary.json").read_bytes())["admission"]
    spec = registry()["H2"]["spec"]
    calls = []

    def post(self, url, **kwargs):
        payload = kwargs["json"]
        assert payload["max_tokens"] == 20000
        assert "propose_route" not in payload["messages"][0]["content"]
        calls.append(payload["model"])
        return httpx.Response(
            200,
            json=dict(
                content=[],
                stop_reason="max_tokens",
                usage=dict(input_tokens=4000, output_tokens=20000),
            ),
        )

    def submit(board, pts, path):
        return next(
            r["attempts"][0]
            for r in data["rows"]
            if r["task"] == "H2" and r["attempts"][0]["points"][1:-1] == pts
        )

    monkeypatch.setattr(comparison, "prepare", lambda *a: SimpleNamespace(spec=spec))
    monkeypatch.setattr(comparison, "submit", submit)
    monkeypatch.setattr(comparison, "kicad_version", lambda: data["kicad"])
    monkeypatch.setattr(comparison, "maps", lambda board: data["views"]["H2"])
    monkeypatch.setattr(gate20, "verify", lambda *a: preflight)
    monkeypatch.setattr(comparison.RedEDA, "_resolve_api_key", lambda self: "dummy")
    monkeypatch.setattr(httpx.Client, "post", post)
    out = tmp_path / "study"
    args = [
        "eval",
        "run",
        "--case",
        "H2",
        "--live",
        "--profile",
        "paired",
        "--preflight",
        str(tmp_path / "check"),
        "--out",
        str(out),
    ]
    assert main(args) == 1
    archive = audit.read_archive(out / "summary.json")
    assert set(archive["stopped"]) == set(matrix.CORE4)
    overview = archive["coverage"]["overview"]
    assert (overview["remaining"], overview["runtime_errors"]) == (40, 8)
    assert overview["output_tokens"] == 8 * 20000
    assert all(c["pass_at_1"] is None for c in archive["coverage"]["cells"] if c["arm"] == "agent")
    assert main(args) == 2
    assert sorted(calls) == sorted(matrix.CORE4 * 2)


def test_published_h2_is_censored_and_costs_include_empty_responses():
    data = audit.read_archive(DOC / "h2.json")
    assert set(data["admission"]["admitted"]) == set(matrix.CORE4)
    assert data["plan"]["arms"] == ["agent"]
    paid = [r for r in data["rows"] if r["provider"] != "local"]
    totals = data["coverage"]["overview"]
    assert len(paid) == 13 and totals["remaining"] == 35
    assert (totals["input_tokens"], totals["output_tokens"]) == (67022, 263470)
    assert not data["global_reason"] and set(data["stopped"]) == set(matrix.CORE4)
    assert all(r["arm"] == "agent" and r["task"] == "H2" for r in paid)
    assert not any(e["tool"] == "propose_route" for r in paid for e in r["events"])
    passes = [r for r in paid if r["status"] == "passed"]
    assert len(passes) == 4
    assert len({json.dumps(r["attempts"][-1]["points"]) for r in passes}) == 3
    assert all(r["attempts"][-1]["metrics"]["gap_mm"] == 0 for r in passes)
    errors = [r for r in paid if r["status"] == "runtime_error"]
    assert len(errors) == 9
    for row in errors:
        assert row["transport"][-1]["stop"] == "max_tokens"
        assert row["transport"][-1]["reported"][1] == 20000 and not row["submissions"]
    pairs = [p for p in data["coverage"]["pairs"] if p["arm"] == "agent"]
    assert all(p["pass_delta"] is None for p in pairs)
    requests = [r["events"][0]["args"]["bounds"] for r in paid if r["regime"] == "region"]
    assert requests == [registry()["H2"]["spec"]["window"]] * 3
