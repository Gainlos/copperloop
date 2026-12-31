"""Offline coverage for the five-model calibration preflight and its evidence."""

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from copperloop.evaluation import calibration, matrix


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def make_view():
    return {
        "brief": {
            "ends": [[0.0, 0.0], [2.0, 1.0]],
            "window": [-1.0, -1.0, 3.0, 2.0],
            "width_mm": 0.25,
            "length_limit_mm": 10.0,
            "gap_limit_mm": 1.0,
            "start": [[0.0, 0.0], [1.0, 0.0], [2.0, 1.0]],
            "pads": [
                [rect(-0.2, -0.2, 0.2, 0.2)],
                [rect(1.8, 0.8, 2.2, 1.2)],
            ],
        },
        "reference": [[rect(-1.0, -1.0, 3.0, 2.0)]],
        "blocked": [],
    }


@pytest.fixture
def preflight(tmp_path, monkeypatch):
    calls = []

    def fake(self, url, **kwargs):
        payload = kwargs["json"]
        calls.append(payload)
        tool = (
            {"tool": "inspect_window", "area": "both"}
            if len(payload["messages"]) == 1
            else {"tool": "propose_route"}
        )
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": json.dumps(tool)}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 2},
            },
        )

    monkeypatch.setattr(matrix, "catalog", lambda: dict.fromkeys(matrix.MODELS, []))
    monkeypatch.setattr(calibration, "_view", lambda cache: make_view())
    monkeypatch.setattr(calibration.Client, "_resolve_api_key", lambda self: "dummy")
    monkeypatch.setattr(httpx.Client, "post", fake)
    root = tmp_path / "preflight"
    cache = tmp_path / "cache"
    return root, cache, calls


def test_run_and_verify_five_models(preflight):
    root, cache, calls = preflight
    assert asyncio.run(calibration.run(root, cache)) is True
    assert len(calls) == 10
    assert [p["model"] for p in calls] == [m for m in matrix.MODELS for _ in range(2)]
    assert all(p["max_tokens"] == 6000 and "output_config" not in p for p in calls)
    assert len(list(root.glob("*.jsonl"))) == 5
    gate = json.loads((root / "gate.json").read_bytes())
    assert gate["passed"] is True
    assert calibration.verify(root, cache) is None
    assert len(calls) == 10


@pytest.mark.parametrize("case", ["modified", "missing", "extra", "stale", "swapped", "false_gate"])
def test_verify_rejects_bad_evidence(preflight, case):
    root, cache, calls = preflight
    assert asyncio.run(calibration.run(root, cache)) is True
    if case == "modified":
        path = root / "2.json"
        row = json.loads(path.read_bytes())
        row["events"][0]["reply"]["reference"] = []
        path.write_text(json.dumps(row))
    elif case == "missing":
        (root / "3.json").unlink()
    elif case == "extra":
        log = root / "1.jsonl"
        log.write_text(
            log.read_text()
            + json.dumps(
                {"model": matrix.MODELS[0], "http": 200, "stop": "end_turn", "reported": [10, 2]}
            )
            + "\n"
        )
    elif case == "stale":
        gate = json.loads((root / "gate.json").read_bytes())
        gate["completed"] = time.time() - 3601
        (root / "gate.json").write_text(json.dumps(gate))
    elif case == "swapped":
        one, two = root / "1.json", root / "2.json"
        first, second = one.read_bytes(), two.read_bytes()
        one.write_bytes(second)
        two.write_bytes(first)
    else:
        gate = json.loads((root / "gate.json").read_bytes())
        gate["passed"] = False
        (root / "gate.json").write_text(json.dumps(gate))
    with pytest.raises(ValueError):
        calibration.verify(root, cache)
    assert len(calls) == 10


def test_502_first_request_stops_without_extra_calls(tmp_path, monkeypatch):
    calls = []

    def fake(self, url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(502)

    monkeypatch.setattr(matrix, "catalog", lambda: dict.fromkeys(matrix.MODELS, []))
    monkeypatch.setattr(calibration, "_view", lambda cache: make_view())
    monkeypatch.setattr(calibration.Client, "_resolve_api_key", lambda self: "dummy")
    monkeypatch.setattr(httpx.Client, "post", fake)
    root, cache = tmp_path / "preflight", tmp_path / "cache"
    assert asyncio.run(calibration.run(root, cache)) is False
    assert len(calls) == 1
    gate = json.loads((root / "gate.json").read_bytes())
    assert gate["passed"] is False
    with pytest.raises(ValueError):
        calibration.verify(root, cache)


def test_fifth_failure_cannot_be_overridden_by_flipping_gate(preflight, monkeypatch):
    root, cache, calls = preflight
    original = httpx.Client.post

    def respond(self, url, **kwargs):
        if kwargs["json"]["model"] == matrix.MODELS[-1]:
            calls.append(kwargs["json"])
            return httpx.Response(502)
        return original(self, url, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", respond)
    assert not asyncio.run(calibration.run(root, cache))
    assert len(calls) == 9
    summary = json.loads((root / "summary.json").read_bytes())
    assert summary["passed"] == 4 and not summary["eligible"]
    assert summary["results"][-1]["error"] == "http_502"
    (root / "gate.json").write_text(json.dumps(dict(completed=time.time(), passed=True)))
    out = root.parent / "blocked"
    with pytest.raises(ValueError, match="blocked"):
        asyncio.run(matrix.execute(out, cache, matrix.calibrated(["E14"]), 4, preflight=root))
    assert not out.exists()
    assert len(calls) == 9


def test_real_breaker_survives_deleted_marker_and_parallel_job_request(preflight, monkeypatch):
    root, cache, calls = preflight
    assert asyncio.run(calibration.run(root, cache))
    plan = matrix.calibrated(["E14"])
    out = root.parent / "interrupted"
    original = matrix.session

    async def with_controls(board, view, item, path, provider):
        if item["provider"] == "local":
            return dict(**item, status="passed", runtime=None)
        return await original(board, view, item, path, provider)

    def respond(self, url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(502)

    monkeypatch.setattr(httpx.Client, "post", respond)
    monkeypatch.setattr(matrix, "session", with_controls)
    monkeypatch.setattr(
        matrix, "prepare", lambda k, p, c: SimpleNamespace(spec=matrix.registry()[k]["spec"])
    )
    monkeypatch.setattr(matrix, "public", lambda b: make_view())
    monkeypatch.setattr(matrix, "kicad_version", lambda: "test")
    assert asyncio.run(matrix.execute(out, cache, plan, 8, preflight=root)) is None
    assert json.loads((out / "breaker.json").read_bytes()) == {"reason": "http_error", "session": 5}
    assert not (out / "summary.json").exists()
    assert "502" in json.loads((out / "session-0005/result.json").read_bytes())["runtime"]
    assert len(calls) == 11
    (out / "breaker.json").unlink()
    with pytest.raises(ValueError, match="breaker"):
        asyncio.run(matrix.execute(out, cache, plan, 8, preflight=root, resume=True))
    assert (out / "breaker.json").is_file()
    assert len(calls) == 11


def test_core4_preflight_runs_and_verifies_without_redatlas(preflight):
    root, cache, calls = preflight
    assert asyncio.run(calibration.run(root, cache, cohort="core4")) is True

    models = [m["model"] for m in matrix.calibrated(["E14"], cohort="core4")["models"]]
    assert len(calls) == 8
    assert [p["model"] for p in calls] == [m for m in models for _ in range(2)]
    assert all(p["model"] != "RedAtlas1.2-27B-Instruct" for p in calls)
    for call in calls[1::2]:
        maps, instruction = call["messages"][-1]["content"].split("\n", 1)
        assert set(json.loads(maps)) == {"reference", "blocked"}
        assert "propose_route" in instruction
    assert all(p["max_tokens"] == 6000 and "output_config" not in p for p in calls)
    assert sorted(p.name for p in root.glob("*.jsonl")) == [
        "1.jsonl",
        "2.jsonl",
        "3.jsonl",
        "4.jsonl",
    ]
    assert all((root / f"{i}.json").is_file() for i in range(1, 5))
    assert not (root / "5.json").exists() and not (root / "5.jsonl").exists()

    plan = json.loads((root / "plan.json").read_bytes())
    assert plan["plan"] == matrix.calibrated(["E14"], cohort="core4")
    assert plan["plan"]["cohort"] == "core4"
    assert json.loads((root / "gate.json").read_bytes())["passed"] is True
    summary = json.loads((root / "summary.json").read_bytes())
    assert summary["cohort"] == "core4"
    assert summary["protocol"] == "copperloop-eval-0.9.1"
    assert summary["required"] == summary["passed"] == 4
    assert summary["eligible"] is True
    assert [r["model"] for r in summary["results"]] == models
    assert calibration.verify(root, cache, cohort="core4") is None
    assert len(calls) == 8


def test_preflight_cohorts_do_not_cross_accept(preflight):
    core_root, cache, calls = preflight
    full_root = core_root.parent / "full"
    assert asyncio.run(calibration.run(core_root, cache, cohort="core4")) is True
    assert len(calls) == 8
    with pytest.raises(ValueError):
        calibration.verify(core_root, cache)
    assert len(calls) == 8

    assert asyncio.run(calibration.run(full_root, cache)) is True
    assert len(calls) == 18
    assert [p["model"] for p in calls[8:]] == [m for m in matrix.MODELS for _ in range(2)]
    assert calibration.verify(full_root, cache) is None
    with pytest.raises(ValueError):
        calibration.verify(full_root, cache, cohort="core4")
    assert calibration.verify(core_root, cache, cohort="core4") is None
    assert len(calls) == 18
