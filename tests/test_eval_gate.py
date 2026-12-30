"""Offline gate tests for calibrated v0.9.1 plan, preflight, breaker and audit."""

import asyncio
import json
import sys
import types
from types import SimpleNamespace

import pytest

import copperloop.evaluation as eval_pkg
from copperloop.cli import main
from copperloop.evaluation import audit, matrix, runner
from copperloop.evaluation import session as eval_session


def _calibrated_models():
    return [
        {
            "provider": "rededa",
            "model": "cal-model",
            "api_protocol": "anthropic-messages",
            "reasoning_effort": "medium",
        }
    ]


def _make_view(task="E14"):
    spec = matrix.registry()[task]["spec"]
    a, b = spec["ends"]
    return {
        "brief": {
            "window": spec["window"],
            "ends": spec["ends"],
            "gap_limit_mm": spec["gap_limit_mm"],
            "length_limit_mm": spec["length_limit_mm"],
            "width_mm": spec["width_mm"],
            "pads": [],
            "start": [a, b],
        },
        "reference": [],
        "blocked": [],
    }


def _make_passing_row(item, spec, suggestion):
    arm = item["arm"]
    control = arm in ("naive", "solver")
    a, b = spec["ends"]
    naive = [] if a[0] == b[0] or a[1] == b[1] else [[b[0], a[1]]]
    waypoints = naive if arm == "naive" else suggestion
    points = audit.Route(waypoints=waypoints).path(spec["ends"])
    trial = {
        "passed": True,
        "outcome": "passed",
        "points": points,
        "checks": {
            "chain": True,
            "reference": True,
            "locked": True,
            "drc": True,
            "connected": True,
            "no_dangling": True,
        },
        "errors": 0,
        "opens": 0,
        "metrics": {
            "gap_mm": 0.0,
            "exposed_mm": 0.5,
            "length_mm": min(1.0, spec["length_limit_mm"]),
        },
    }
    reply = eval_session.feedback(trial)
    events = []
    if item["regime"] == "mcp":
        events.append(
            {
                "tool": "inspect_window",
                "args": {"area": "both"},
                "reply": {"reference": [], "blocked": []},
                "input_tokens": 0 if control else 10,
                "output_tokens": 0 if control else 5,
            }
        )
    events.append(
        {
            "tool": "submit",
            "args": {"waypoints": waypoints},
            "reply": reply,
            "input_tokens": 0 if control else 12,
            "output_tokens": 0 if control else 6,
        }
    )
    return {
        **item,
        "status": "passed",
        "runtime": None,
        "attempts": [trial],
        "submissions": 1,
        "events": events,
        "input_tokens": sum(e["input_tokens"] for e in events),
        "output_tokens": sum(e["output_tokens"] for e in events),
        "elapsed_s": 0.01,
    }


def _install_fakes(monkeypatch, *, verify_fn=None, run_fn=None, breaker_cls=None, client_cls=None):
    models = _calibrated_models()
    created_clients = []

    class FakeClient:
        def __init__(self, model, reasoning_effort, *, audit_log=None):
            self.model = model
            self.reasoning_effort = reasoning_effort
            self.audit_log = audit_log
            created_clients.append(self)

        def manifest(self):
            return {
                "provider": "rededa",
                "model": self.model,
                "api_protocol": "anthropic-messages",
                "reasoning_effort": self.reasoning_effort,
            }

    class FakeBreaker:
        def observe(self, row):
            return None

    cal_mod = types.ModuleType("copperloop.evaluation.calibration")
    cal_mod.configs = lambda: [dict(m) for m in models]
    cal_mod.verify = verify_fn or (lambda preflight, cache: None)
    cal_mod.run = run_fn or (lambda out, cache: asyncio.sleep(0, result=True))
    cal_mod.Client = client_cls or FakeClient

    brk_mod = types.ModuleType("copperloop.evaluation.breaker")
    brk_mod.Breaker = breaker_cls or FakeBreaker

    monkeypatch.setitem(sys.modules, "copperloop.evaluation.calibration", cal_mod)
    monkeypatch.setattr(eval_pkg, "calibration", cal_mod, raising=False)
    monkeypatch.setitem(sys.modules, "copperloop.evaluation.breaker", brk_mod)
    monkeypatch.setattr(eval_pkg, "breaker", brk_mod, raising=False)
    return cal_mod, brk_mod, created_clients


def _stub_runtime(monkeypatch, *, session_fn=None):
    monkeypatch.setattr(matrix, "kicad_version", lambda: "9.0.0-test")
    monkeypatch.setattr(
        matrix,
        "prepare",
        lambda key, dest, cache: SimpleNamespace(spec=matrix.registry()[key]["spec"]),
    )
    monkeypatch.setattr(matrix, "public", lambda board: _make_view(board.spec["task"]))
    if session_fn is not None:
        monkeypatch.setattr(matrix, "session", session_fn)


def test_calibrated_plan_preserves_v090_and_overrides_fields(monkeypatch):
    _install_fakes(monkeypatch)
    base = matrix.design(["E14", "H1", "H2"], True)
    cal = matrix.calibrated(["E14", "H1", "H2"])

    assert base["protocol"] == "copperloop-eval-0.9.0"
    assert base["limits"]["output_per_request"] == 1900
    assert eval_session.LIMITS["output_per_request"] == 1900

    assert cal["protocol"] == "copperloop-eval-0.9.1"
    assert cal["models"] == _calibrated_models()
    assert cal["limits"] == {**base["limits"], "output_per_request": 6000}
    assert cal["limits"] is not eval_session.LIMITS
    for key in ("tasks", "k", "source", "regimes", "controls", "arms"):
        assert cal[key] == base[key]


def test_cli_plan_default_live_is_frozen_and_calibrated_flag_emits_v091(tmp_path, monkeypatch):
    _install_fakes(monkeypatch)
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog reached"))

    d_default = tmp_path / "default"
    assert main(["eval", "plan", "--live", "--out", str(d_default)]) == 0
    assert json.loads((d_default / "plan.json").read_bytes()) == matrix.design(
        list(matrix.registry()), True
    )

    d_cal = tmp_path / "calibrated"
    assert main(["eval", "plan", "--live", "--calibrated", "--out", str(d_cal)]) == 0
    assert json.loads((d_cal / "plan.json").read_bytes()) == matrix.calibrated(
        list(matrix.registry())
    )

    d_bad = tmp_path / "bad"
    assert main(["eval", "plan", "--calibrated", "--out", str(d_bad)]) != 0
    assert not d_bad.exists()


def test_cli_preflight_requires_live_and_maps_bool_to_exit_code(tmp_path, monkeypatch):
    calls = []

    async def run_true(out, cache):
        calls.append((out, cache))
        return True

    async def run_false(out, cache):
        calls.append((out, cache))
        return False

    _install_fakes(monkeypatch, run_fn=run_true)

    assert main(["eval", "preflight", "--out", str(tmp_path / "pf0")]) != 0
    assert calls == []

    pf1 = tmp_path / "pf1"
    cache = tmp_path / "cache"
    assert main(["eval", "preflight", "--live", "--out", str(pf1), "--cache", str(cache)]) == 0
    assert calls == [(pf1, cache)]

    _install_fakes(monkeypatch, run_fn=run_false)
    pf2 = tmp_path / "pf2"
    assert main(["eval", "preflight", "--live", "--out", str(pf2), "--cache", str(cache)]) == 1
    assert calls[-1] == (pf2, cache)


def test_cli_run_live_requires_preflight_and_uses_calibrated_plan(tmp_path, monkeypatch):
    _install_fakes(monkeypatch)
    seen = {}

    async def fake_execute(root, cache, plan, jobs, *, resume=False, limit=None, preflight=None):
        seen.update(
            root=root,
            cache=cache,
            plan=plan,
            jobs=jobs,
            resume=resume,
            limit=limit,
            preflight=preflight,
        )
        return None

    monkeypatch.setattr(runner, "execute", fake_execute)

    assert main(["eval", "run", "--live", "--out", str(tmp_path / "missing_pf")]) != 0
    assert seen == {}

    pf = tmp_path / "pf"
    out = tmp_path / "run"
    assert (
        main(
            [
                "eval",
                "run",
                "--live",
                "--case",
                "E14",
                "--preflight",
                str(pf),
                "--out",
                str(out),
                "--limit",
                "1",
            ]
        )
        == 0
    )
    assert seen["plan"] == matrix.calibrated(["E14"])
    assert seen["preflight"] == pf


def test_execute_rejects_legacy_live_plan_outside_offline_validation(tmp_path, monkeypatch):
    verify_calls = []
    _install_fakes(monkeypatch, verify_fn=lambda pf, cache: verify_calls.append((pf, cache)))
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog reached"))

    legacy = matrix.design(["E14"], True)

    # Offline validation still detects incomplete sessions first.
    d_incomplete = tmp_path / "incomplete"
    matrix.install(d_incomplete, legacy)
    (d_incomplete / "session-0001").mkdir()
    with pytest.raises(ValueError, match="incomplete"):
        asyncio.run(matrix.execute(d_incomplete, None, legacy, 2, resume=True))
    assert verify_calls == []

    # Clean legacy live run is rejected before execution or writing plan.json.
    d_legacy = tmp_path / "legacy"
    with pytest.raises(ValueError, match="calibrated"):
        asyncio.run(matrix.execute(d_legacy, None, legacy, 2, preflight=tmp_path / "pf"))
    assert not (d_legacy / "plan.json").exists()
    assert verify_calls == []


def test_execute_live_requires_verified_preflight_and_skips_catalog(tmp_path, monkeypatch):
    verified = []

    def fail_verify(pf, cache):
        verified.append((pf, cache))
        raise ValueError("preflight invalid")

    _install_fakes(monkeypatch, verify_fn=fail_verify)
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog should be skipped"))
    plan = matrix.calibrated(["E14"])

    with pytest.raises(ValueError, match="preflight"):
        asyncio.run(matrix.execute(tmp_path / "no_pf", None, plan, 2))
    assert not (tmp_path / "no_pf" / "plan.json").exists()

    pf = tmp_path / "pf"
    with pytest.raises(ValueError, match="preflight invalid"):
        asyncio.run(matrix.execute(tmp_path / "bad_pf", tmp_path / "cache", plan, 2, preflight=pf))
    assert verified == [(pf, tmp_path / "cache")]
    assert not (tmp_path / "bad_pf" / "plan.json").exists()


def test_execute_paid_uses_calibration_client_serializes_and_validates(tmp_path, monkeypatch):
    verified = []
    _, _, created_clients = _install_fakes(
        monkeypatch, verify_fn=lambda pf, cache: verified.append((pf, cache))
    )
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog should be skipped"))
    monkeypatch.setattr(matrix, "RedEDA", lambda *a, **kw: pytest.fail("RedEDA used directly"))

    in_flight = 0
    max_in_flight = 0
    seen_providers = []
    spec = matrix.registry()["E14"]["spec"]
    suggestion = audit.solve(_make_view("E14"))

    async def fake_session(board, view, item, path, provider):
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        await asyncio.sleep(0)
        in_flight -= 1
        seen_providers.append((item["provider"], provider))
        return _make_passing_row(item, spec, suggestion)

    _stub_runtime(monkeypatch, session_fn=fake_session)
    plan = matrix.calibrated(["E14"])
    root = tmp_path / "paid"
    pf = tmp_path / "pf"
    cache = tmp_path / "cache"

    summary = asyncio.run(matrix.execute(root, cache, plan, 4, preflight=pf))

    assert summary is not None
    assert (root / "summary.json").is_file()
    assert not (root / "breaker.json").exists()
    assert verified == [(pf, cache)]
    assert max_in_flight == 1
    paid_count = sum(1 for p, _ in seen_providers if p != "local")
    assert paid_count == len(created_clients) == 12
    assert all(
        (p == "local" and client is None) or (p != "local" and client in created_clients)
        for p, client in seen_providers
    )
    audit.validate(summary)


def test_breaker_trips_stops_immediately_persists_no_summary_and_blocks_resume(
    tmp_path, monkeypatch
):
    executed = []

    class TripOnSecond:
        def __init__(self):
            self.count = 0

        def observe(self, row):
            self.count += 1
            return "provider_overload" if self.count >= 2 else None

    _install_fakes(monkeypatch, breaker_cls=TripOnSecond)
    spec = matrix.registry()["E14"]["spec"]
    suggestion = audit.solve(_make_view("E14"))

    async def fake_session(board, view, item, path, provider):
        executed.append((item["arm"], item["regime"]))
        return _make_passing_row(item, spec, suggestion)

    _stub_runtime(monkeypatch, session_fn=fake_session)
    plan = matrix.calibrated(["E14"])
    root = tmp_path / "tripped"
    pf = tmp_path / "pf"

    result = asyncio.run(matrix.execute(root, None, plan, 4, preflight=pf))

    assert result is None
    assert len(executed) == 2
    assert not (root / "summary.json").exists()
    breaker_file = root / "breaker.json"
    assert breaker_file.is_file()
    assert json.loads(breaker_file.read_bytes()) == {"reason": "provider_overload", "session": 2}

    # Resume is disallowed while breaker.json exists.
    with pytest.raises(ValueError, match="breaker"):
        asyncio.run(matrix.execute(root, None, plan, 4, resume=True, preflight=pf))
    assert len(executed) == 2

    # Deleting breaker.json still disallows resume via re-observing existing sessions.
    breaker_file.unlink()
    with pytest.raises(ValueError, match="provider_overload"):
        asyncio.run(matrix.execute(root, None, plan, 4, resume=True, preflight=pf))
    assert len(executed) == 2
    assert breaker_file.is_file()
    assert json.loads(breaker_file.read_bytes()) == {"reason": "provider_overload", "session": 2}


def test_breaker_observes_resumed_once_and_no_summary_on_last_session_trip(tmp_path, monkeypatch):
    observed_per_run = []

    class TripOnLast:
        def __init__(self):
            self.seen = []
            observed_per_run.append(self.seen)

        def observe(self, row):
            self.seen.append((row["arm"], row["regime"], row["repeat"]))
            return "last_session_trip" if len(self.seen) == 16 else None

    _install_fakes(monkeypatch, breaker_cls=TripOnLast)
    spec = matrix.registry()["E14"]["spec"]
    suggestion = audit.solve(_make_view("E14"))

    async def fake_session(board, view, item, path, provider):
        return _make_passing_row(item, spec, suggestion)

    _stub_runtime(monkeypatch, session_fn=fake_session)
    plan = matrix.calibrated(["E14"])
    assert len(list(matrix.schedule(plan))) == 16
    root = tmp_path / "resume_trip"
    pf = tmp_path / "pf"

    partial = asyncio.run(matrix.execute(root, None, plan, 2, limit=2, preflight=pf))
    assert partial is None
    assert not (root / "breaker.json").exists()
    assert len(observed_per_run[-1]) == 2

    resumed = asyncio.run(matrix.execute(root, None, plan, 2, resume=True, preflight=pf))
    assert resumed is None
    assert len(observed_per_run[-1]) == 16
    assert not (root / "summary.json").exists()
    assert json.loads((root / "breaker.json").read_bytes()) == {
        "reason": "last_session_trip",
        "session": 16,
    }


def test_offline_controls_remain_fast_without_calibration_or_breaker(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "copperloop.evaluation.calibration", None)
    monkeypatch.setitem(sys.modules, "copperloop.evaluation.breaker", None)
    monkeypatch.delattr(eval_pkg, "calibration", raising=False)
    monkeypatch.delattr(eval_pkg, "breaker", raising=False)
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog reached"))

    spec = matrix.registry()["E14"]["spec"]
    suggestion = audit.solve(_make_view("E14"))

    async def fake_session(board, view, item, path, provider):
        assert provider is None
        return _make_passing_row(item, spec, suggestion)

    _stub_runtime(monkeypatch, session_fn=fake_session)
    plan = matrix.design(["E14"], False)
    root = tmp_path / "offline"

    summary = asyncio.run(matrix.execute(root, None, plan, 4))
    assert summary is not None
    assert (root / "summary.json").is_file()
    assert len(summary["rows"]) == 4
    audit.validate(summary)


def test_audit_validate_rejects_tampered_calibrated_plan(tmp_path, monkeypatch):
    _install_fakes(monkeypatch)
    spec = matrix.registry()["E14"]["spec"]
    suggestion = audit.solve(_make_view("E14"))

    async def fake_session(board, view, item, path, provider):
        return _make_passing_row(item, spec, suggestion)

    _stub_runtime(monkeypatch, session_fn=fake_session)
    plan = matrix.calibrated(["E14"])
    summary = asyncio.run(matrix.execute(tmp_path / "ok", None, plan, 2, preflight=tmp_path / "pf"))
    audit.validate(summary)

    tampered = json.loads(json.dumps(summary))
    tampered["plan"]["limits"]["output_per_request"] = 1900
    with pytest.raises(ValueError, match="protocol"):
        audit.validate(tampered)
