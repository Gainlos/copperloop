"""Offline checks for the v0.9.2 20k calibrated evaluation profile."""

import json

import httpx
import pytest
from test_eval_preflight_evidence import preflight as preflight  # noqa: F401

from copperloop.cli import main
from copperloop.evaluation import matrix
from copperloop.rededa import RedEDA

REDATLAS = "RedAtlas1.2-27B-Instruct"


def test_cli_plan_profile_20k_and_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog reached"))
    out = tmp_path / "plan"
    assert main(["eval", "plan", "--live", "--profile", "20k", "--out", str(out)]) == 0
    plan = json.loads((out / "plan.json").read_bytes())

    assert plan["protocol"] == "copperloop-eval-0.9.2"
    limits = plan["limits"]
    assert limits["output_per_request"] == 20000
    assert limits["timeout_s"] == 360
    assert limits["reported_tokens"] == 24000
    models = [m["model"] for m in plan["models"]]
    assert models == list(matrix.CORE4)
    assert REDATLAS not in models

    rows = list(matrix.schedule(plan))
    controls = [r for r in rows if r["arm"] in plan["controls"]]
    live = [r for r in rows if r["arm"] in plan["arms"]]
    assert len(controls) == 12
    assert len(live) == 144
    assert len(rows) == 156
    assert plan["k"] == 3
    assert {r["repeat"] for r in live} == {1, 2, 3}
    assert len(plan["arms"]) == len(plan["regimes"]) == 2
    assert {(r["arm"], r["regime"]) for r in live} == {
        (arm, regime) for arm in plan["arms"] for regime in plan["regimes"]
    }
    assert all(r["model"] != REDATLAS for r in rows)


def test_cli_preflight_profile_20k_requires_live(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("preflight without --live reached the provider")

    monkeypatch.setattr(httpx.Client, "post", unexpected)
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("catalog reached"))
    monkeypatch.setattr(RedEDA, "_resolve_api_key", lambda self: pytest.fail("key read"))
    out = tmp_path / "pf"
    assert main(["eval", "preflight", "--profile", "20k", "--out", str(out)]) != 0
    assert not out.exists()


def test_cli_preflight_profile_20k(preflight, monkeypatch):
    root, cache, calls = preflight
    monkeypatch.setattr(RedEDA, "_resolve_api_key", lambda self: "dummy")
    assert (
        main(
            [
                "eval",
                "preflight",
                "--live",
                "--profile",
                "20k",
                "--out",
                str(root),
                "--cache",
                str(cache),
            ]
        )
        == 0
    )
    assert len(calls) == 8
    assert [p["model"] for p in calls] == [m for m in matrix.CORE4 for _ in range(2)]
    assert all(p["max_tokens"] == 20000 for p in calls)
    assert all("output_config" not in p for p in calls)
