"""Protocol integrity without provider traffic or network downloads."""

import asyncio
import json
import shutil
import tomllib
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from copperloop.cli import main
from copperloop.evaluation import audit, matrix, runner
from copperloop.evaluation.harbor import bundle
from copperloop.real.sources import DEFAULT_CACHE

DOC = Path("docs/evaluation")
CONTROLS = DOC / "controls.json"


def test_offline_archive_and_renderer(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("offline reports cannot execute a provider or native program")

    monkeypatch.setattr(audit, "kicad_version", unexpected)
    monkeypatch.setattr(matrix, "catalog", unexpected)
    schema = json.loads(Path(audit.__file__).with_name("summary.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    controls = audit.read_archive(CONTROLS)
    Draft202012Validator(schema).validate(controls)
    assert {r["task"] for r in controls["rows"]} == {"E14", "H1", "H2"}
    dest = tmp_path / "report.html"
    assert main(["eval", "report", str(CONTROLS), "--out", str(dest)]) == 0
    assert "__EVAL_DATA__" not in dest.read_text()
    assert "未重新执行 KiCad" in dest.read_text()
    controls["kicad"] = "</script><script>bad()"
    audit.report(controls, dest)
    assert "<script>bad()" not in dest.read_text()


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "reorder",
        "score",
        "action",
        "reply",
        "usage",
        "budget",
        "coordinate",
        "view",
        "label",
    ],
)
def test_reject_archive_edits(mutation):
    data = json.loads(CONTROLS.read_bytes())
    rows = data["rows"]
    event = rows[0]["events"][0]
    if mutation == "missing":
        rows.pop()
    elif mutation == "reorder":
        rows.reverse()
    elif mutation == "score":
        data["statistics"]["groups"][0]["pass@1"] = 0.9
    elif mutation == "action":
        event["args"]["waypoints"] = []
    elif mutation == "reply":
        rows[1]["events"][0]["reply"]["blocked"] = []
    elif mutation == "usage":
        event["input_tokens"] = 1
    elif mutation == "budget":
        data["plan"]["limits"]["actions"] = 500
    elif mutation == "coordinate":
        rows[0]["attempts"][0]["points"][0][1] += 1
    elif mutation == "view":
        data["boards"]["H2"]["reference"] = []
    elif mutation == "label":
        rows[0]["runtime"] = "unreported"
    with pytest.raises(ValueError):
        audit.validate(data)


def test_reject_incomplete_before_contacting_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("provider reached"))
    plan = matrix.design(["E14"], True)
    matrix.install(tmp_path, plan)
    (tmp_path / "session-0021").mkdir()
    with pytest.raises(ValueError, match="incomplete"):
        asyncio.run(matrix.execute(tmp_path, None, plan, 4, resume=True))


def test_paid_plan_is_pure(tmp_path, monkeypatch):
    monkeypatch.setattr(matrix, "catalog", lambda: pytest.fail("provider reached"))
    assert main(["eval", "plan", "--out", str(tmp_path), "--live"]) == 0
    assert (tmp_path / "plan.json").read_bytes() == (DOC / "plan.json").read_bytes()


def test_harbor_bundle_separates_agent_and_verifier(monkeypatch, tmp_path):
    import copperloop.evaluation.harbor as module

    r = matrix.registry()["H1"]
    base = tmp_path / "cache"
    files = base / r["spec"]["project"] / r["source"]["commit"]
    files.mkdir(parents=True)
    for key in r["source"]["files"]:
        (files / Path(key).name).write_text("source")
    monkeypatch.setattr(module, "source_files", lambda *a: None)
    monkeypatch.setattr(module, "prepare", lambda *a: None)
    monkeypatch.setattr(module, "public", lambda _b: {"brief": "order"})
    dest = tmp_path / "task"
    bundle("H1", dest, base)
    config = tomllib.loads((dest / "task.toml").read_text())
    assert config["verifier"]["environment_mode"] == "separate"
    assert config["artifacts"] == ["/app/submission.json"]
    assert {p.name for p in (dest / "environment").iterdir()} == {
        "window.json",
        "Dockerfile",
        "docker-compose.yaml",
    }
    assert "network_mode: none" in (dest / "environment/docker-compose.yaml").read_text()
    assert "eval grade H1" in (dest / "tests/test.sh").read_text()
    assert not (dest / "solution").exists()


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not all((DEFAULT_CACHE / r["spec"]["project"]).exists() for r in matrix.registry().values()),
    reason="needs KiCad and pinned evaluation inputs",
)
def test_real_holdout_admission():
    runner.verify(["H1", "H2"], DEFAULT_CACHE, DOC)


def test_frozen_live_archive_is_complete_without_rerunning_remote_calls():
    data = audit.read_archive(DOC / "summary.json")
    schema = json.loads(Path(audit.__file__).with_name("summary.schema.json").read_bytes())
    Draft202012Validator(schema).validate(data)
    assert data["plan"] == json.loads((DOC / "plan.json").read_bytes())
    rows = data["rows"][12:]
    assert len(rows) == 180
    assert sum(row["status"] == "runtime_error" for row in rows) == 178
    assert sum(row["submissions"] for row in rows) == 1
    winner = next(row for row in rows if row["status"] == "passed")
    assert winner["events"][-2]["reply"] == winner["events"][-1]["args"]
    assert winner["attempts"][0]["points"] == data["rows"][4]["attempts"][0]["points"]
    sidecar = json.loads((DOC / "transport.json").read_bytes())
    assert sidecar["first_session"] == 23 and sidecar["last_session"] == 192
    assert sum(e["stop"] == "max_tokens" for e in sidecar["events"]) == 99
    assert all(set(e) == {"model", "http", "stop", "reported"} for e in sidecar["events"])
