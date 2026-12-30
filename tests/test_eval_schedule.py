"""Offline checks for the frozen evaluation plan, schedule and source cache."""

import hashlib
import json
from pathlib import Path

import pytest

from copperloop.evaluation import matrix, registry


def test_manifest_pins_protocol_models_tasks_and_sources():
    assert matrix.PROTOCOL == "copperloop-eval-0.9.0"
    assert matrix.MODELS == (
        "deepseek-flash",
        "qwen4-max",
        "glm-5.4",
        "MiniMax/MiniMax-M4",
        "RedAtlas1.2-27B-Instruct",
    )
    plan = matrix.design(["E14", "H1", "H2"], live=True)
    frozen = json.loads(Path("docs/evaluation/plan.json").read_bytes())
    assert plan == frozen
    assert len({card["project"] for card in plan["tasks"].values()}) == 3
    assert matrix.design(["E14", "H1", "H2"], live=False)["models"] == []


def test_schedule_balances_and_counterbalances_all_conditions():
    plan = matrix.design(["E14", "H1", "H2"], live=True)
    rows = list(matrix.schedule(plan))
    controls = [row for row in rows if row["arm"] in plan["controls"]]
    trials = [row for row in rows if row["arm"] in plan["arms"]]

    assert len(rows) == len(controls) + len(trials) == 12 + 180
    assert len({row["project"] for row in rows}) == 3

    expected_controls = {
        (task, control, regime)
        for task in plan["tasks"]
        for control in plan["controls"]
        for regime in plan["regimes"]
    }
    assert len(controls) == 12
    assert {(row["task"], row["arm"], row["regime"]) for row in controls} == expected_controls
    for row in controls:
        assert row["provider"] == row["api_protocol"] == "local"
        assert row["model"] == row["arm"] and row["arm"] in plan["controls"]
        assert row["reasoning_effort"] == "none" and row["repeat"] == 1

    expected_trials = {
        (repeat, arm, task, model, regime)
        for repeat in range(1, 4)
        for arm in plan["arms"]
        for task in plan["tasks"]
        for model in matrix.MODELS
        for regime in plan["regimes"]
    }
    trial_keys = [
        (row["repeat"], row["arm"], row["task"], row["model"], row["regime"]) for row in trials
    ]
    assert len(trial_keys) == len(set(trial_keys)) == 180
    assert set(trial_keys) == expected_trials

    groups = {}
    for row in trials:
        key = (row["task"], row["arm"], row["model"], row["repeat"])
        groups.setdefault(key, []).append(row["regime"])
    assert len(groups) == 90
    assert all(set(order) == set(plan["regimes"]) for order in groups.values())

    model_index = {model: i for i, model in enumerate(matrix.MODELS)}
    arm_index = {arm: j for j, arm in enumerate(plan["arms"])}
    for (_, arm, model, repeat), order in groups.items():
        direct_first = (model_index[model] + arm_index[arm] + repeat) % 2
        assert order == (["direct", "mcp"] if direct_first else ["mcp", "direct"])
    for model in matrix.MODELS:
        first = [order[0] for (_, _, name, _), order in groups.items() if name == model]
        assert first.count("direct") == first.count("mcp") == 9


def test_source_files_verifies_cached_inputs_without_network(tmp_path, monkeypatch):
    def offline(url):
        raise AssertionError(url)

    monkeypatch.setattr(registry, "get_bytes", offline)
    contents = {
        "pcb/board.kicad_pcb": b"(kicad_pcb)",
        "pcb/board.kicad_pro": b"{}",
        "LICENSE": b"MIT",
    }
    source = {
        "repo": "owner/project",
        "commit": "deadbeef",
        "files": {path: hashlib.sha256(content).hexdigest() for path, content in contents.items()},
    }
    folder = tmp_path / "project" / "deadbeef"
    folder.mkdir(parents=True)
    for path, content in contents.items():
        (folder / Path(path).name).write_bytes(content)

    assert registry.source_files("project", source, tmp_path) == {
        ".kicad_pcb": contents["pcb/board.kicad_pcb"],
        ".kicad_pro": contents["pcb/board.kicad_pro"],
        "license": contents["LICENSE"],
    }


def test_source_files_rejects_tampered_cache_without_network(tmp_path, monkeypatch):
    def offline(url):
        raise AssertionError(url)

    monkeypatch.setattr(registry, "get_bytes", offline)
    source = {
        "repo": "owner/project",
        "commit": "deadbeef",
        "files": {"LICENSE": hashlib.sha256(b"MIT").hexdigest()},
    }
    folder = tmp_path / "project" / "deadbeef"
    folder.mkdir(parents=True)
    (folder / "LICENSE").write_bytes(b"tampered")

    with pytest.raises(ValueError, match="Unexpected project input"):
        registry.source_files("project", source, tmp_path)


def test_source_files_fetches_pinned_urls_and_verifies_before_write(tmp_path, monkeypatch):
    contents = {"pcb/board.kicad_pcb": b"pcb", "LICENSE": b"MIT"}
    source = {
        "repo": "owner/project",
        "commit": "deadbeef",
        "files": {path: hashlib.sha256(content).hexdigest() for path, content in contents.items()},
    }
    calls = []

    def fake_get_bytes(url):
        calls.append(url)
        if "raw.githubusercontent.com" in url and url.endswith("/LICENSE"):
            raise OSError("raw unavailable")
        if "api.github.com" in url:
            return contents["LICENSE"]
        return contents["pcb/board.kicad_pcb"]

    monkeypatch.setattr(registry, "get_bytes", fake_get_bytes)

    assert registry.source_files("project", source, tmp_path, fetch=True) == {
        ".kicad_pcb": contents["pcb/board.kicad_pcb"],
        "license": contents["LICENSE"],
    }
    assert calls == [
        "https://raw.githubusercontent.com/owner/project/deadbeef/pcb/board.kicad_pcb",
        "https://raw.githubusercontent.com/owner/project/deadbeef/LICENSE",
        "https://api.github.com/repos/owner/project/contents/LICENSE?ref=deadbeef",
    ]
    folder = tmp_path / "project" / "deadbeef"
    assert (folder / "board.kicad_pcb").read_bytes() == contents["pcb/board.kicad_pcb"]
    assert (folder / "LICENSE").read_bytes() == contents["LICENSE"]


def test_source_files_rejects_bad_download_without_caching(tmp_path, monkeypatch):
    source = {
        "repo": "owner/project",
        "commit": "deadbeef",
        "files": {"LICENSE": "0" * 64},
    }
    monkeypatch.setattr(registry, "get_bytes", lambda url: b"tampered")

    with pytest.raises(ValueError, match="Checksum mismatch"):
        registry.source_files("project", source, tmp_path, fetch=True)
    assert not (tmp_path / "project" / "deadbeef").exists()


def test_install_freezes_plan_and_refuses_different_plan(tmp_path):
    root = tmp_path / "nested" / "run"
    plan = {"protocol": matrix.PROTOCOL, "k": 3, "arms": ["agent", "hybrid"]}
    matrix.install(root, plan)
    frozen = root / "plan.json"
    original = frozen.read_bytes()
    assert json.loads(original) == plan

    matrix.install(root, dict(plan))
    assert frozen.read_bytes() == original
    with pytest.raises(ValueError, match="Different frozen experiment"):
        matrix.install(root, {**plan, "k": 2})
    assert frozen.read_bytes() == original
