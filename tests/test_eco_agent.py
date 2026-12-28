import json
import shutil
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from copperloop.cli import main
from copperloop.eco import planner
from copperloop.eco.actions import Decision, Edit, feedback, validate
from copperloop.eco.agent_report import audit
from copperloop.eco.dataset import ORDERS
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

DOC = Path(__file__).resolve().parents[1] / "docs/eco/agent"


def archive():
    return json.loads((DOC / "summary.json").read_bytes())


def test_model_free_dashboard(monkeypatch, tmp_path):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.setattr(planner, "live_model", lambda *a, **kw: pytest.fail("Unexpected provider"))
    assert main(["eco", "report", str(DOC / "summary.json"), "--out", str(tmp_path)]) == 0
    result = next(tmp_path.glob("bench-*"))
    assert (result / "statistics.json").read_bytes() == (DOC / "statistics.json").read_bytes()
    assert "__DATA__" not in (result / "index.html").read_text()
    data = archive()
    assert list(ORDERS) == [r["case"] for r in data["rows"]]
    stats = audit(data)
    assert stats["first"] + stats["recovered"] == stats["passed"]
    assert stats["repairs"] + stats["reviews"] == stats["passed"]
    assert stats["rejected_reviews"] + stats["reviews"] == stats["actions"]["review"]
    for r in data["rows"]:
        assert not set(r["observation"]) & {"case", "score", "grade", "mode", "routes", "decision"}
        assert r["attempts"][-1]["grade"] is not None


def test_explicit_live_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    args = ["eco", "run", "--case", "E03", "--out", str(tmp_path)]
    assert main(args) == 2
    assert main([*args, "--model", "other:model", "--dsh"]) == 2


def test_valid_decision_shapes():
    order = ORDERS["E01"]
    a, b = order.nets
    keep = Edit(net=a, action="keep")
    route = Edit(net=b, action="reroute")
    Decision(edits=[route, keep]).check(order)
    # Wrong reviews must reach the grader, without an automatic replacement.
    Decision(review_net=b).check(order)
    for decision in (
        Decision(),
        Decision(edits=[keep]),
        Decision(edits=[keep, keep]),
        Decision(edits=[route, keep], review_net=a),
        Decision(review_net="other"),
    ):
        with pytest.raises(ValueError):
            decision.check(order)
    with pytest.raises(ValueError):
        Decision.model_validate({"edits": [], "passed": True})
    with pytest.raises(ValueError):
        Edit(net=a, action="selective")


def test_attempt_budget_and_feedback():
    trial = archive()["rows"][0]["attempts"]
    order = ORDERS["E01"]
    repeat = Decision.model_validate(trial[0]["decision"])
    assert feedback(trial[0], 2)["issue"]
    assert feedback(trial[1], 1)["failed"] == ["locality"]
    with pytest.raises(ValueError, match="different"):
        validate(order, trial[:1], repeat)
    with pytest.raises(ValueError, match="remaining"):
        validate(order, trial, repeat)


@pytest.mark.parametrize(
    "field",
    [
        "duplicate",
        "score",
        "review",
        "gap",
        "usage",
        "keep",
        "extra",
        "failed",
        "repeated",
        "issue",
    ],
)
def test_evidence_tampering(field):
    data = archive()
    first, second, *_, last = data["rows"]
    if field == "duplicate":
        data["rows"].append(first)
    if field == "score":
        second["attempts"][0]["grade"]["score"] += 1
    if field == "review":
        last["attempts"][0]["grade"]["checks"]["conflict"] = True
    if field == "gap":
        last["observation"]["nets"]["/LED"]["gap_mm"] += 0.1
    if field == "usage":
        first["usage"]["requests"] = -1
    if field == "keep":
        second["attempts"][0]["decision"]["edits"][0]["action"] = "keep"
    if field == "extra":
        second["attempts"].append(first["attempts"][0])
    if field == "failed":
        first["attempts"][1]["grade"]["score"] = 10
    if field == "repeated":
        first["attempts"][1] = first["attempts"][0]
    if field == "issue":
        first["attempts"][0]["issue"] = None
    with pytest.raises(ValueError):
        audit(data)


def test_no_submission_counted(tmp_path):
    data = archive()
    r = data["rows"][0]
    r.update(attempts=[], error="TimeoutError")
    data["rows"] = [r]
    stats = audit(data)
    assert stats["cases"] == stats["run_errors"] == 1
    assert stats["passed"] == stats["first"] == stats["mean"] == stats["submissions"] == 0


def test_mcp_feedback_loop(tmp_path, monkeypatch):
    # Real MCP transport and host state machine with archived measurements, no API.
    row = archive()["rows"][-1]
    rounds = row["attempts"]
    received = []

    def step(messages, info):
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        received.append([t.name for t in info.function_tools])
        if not replies:
            part = ToolCallPart("inspect_eco", {})
        elif len(replies) <= len(rounds):
            assert replies[0] == row["observation"]
            if len(replies) > 1:
                assert not replies[-1]["passed"]
                assert replies[-1]["remaining"] == 4 - len(replies)
            part = ToolCallPart("submit_eco", {"decision": rounds[len(replies) - 1]["decision"]})
        else:
            assert replies[-1]["passed"] and not replies[-1]["remaining"]
            part = TextPart("Complete.")
        return ModelResponse(parts=[part])

    def setup(folder, order, cache):
        folder.mkdir()
        planner.write(folder / "observation.json", row["observation"])
        return None, row["observation"]

    def measure(before, order, decision, path):
        path.mkdir()
        attempt = rounds[int(path.name) - 1]
        assert decision.model_dump(mode="json") == attempt["decision"]
        return attempt

    monkeypatch.setattr(planner, "live_model", lambda *a, **kw: FunctionModel(step))
    monkeypatch.setattr(planner, "prepare", setup)
    monkeypatch.setattr(planner, "measure", measure)
    monkeypatch.setattr(planner, "kicad_version", lambda: "fixture")
    assert main(["eco", "run", "--case", "E09", "--case", "E09", "--out", str(tmp_path)]) == 0
    assert received == [["inspect_eco"], ["submit_eco"], ["submit_eco"], ["submit_eco"], []]
    summary = json.loads(next(tmp_path.glob("bench-*/summary.json")).read_bytes())
    assert len(summary["rows"]) == 1
    assert summary["rows"][0]["attempts"] == rounds


def test_physical_replay_without_credentials(monkeypatch, tmp_path):
    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / "rp2040" / PLACEMENT_SOURCES["rp2040"]["commit"]).exists()
    ):
        pytest.skip("Requires KiCad and the pinned RP2040 board")
    data = archive()
    data["rows"] = data["rows"][-1:]
    planner.write(tmp_path / "subset.json", data)
    monkeypatch.setattr(planner, "live_model", lambda *a, **kw: pytest.fail("Unexpected model"))
    assert main(["eco", "replay", str(tmp_path / "subset.json"), "--out", str(tmp_path)]) == 0
    folder = next(tmp_path.glob("bench-*")) / "E09"
    assert (folder / "01/submission.kicad_pcb").read_bytes() == (
        folder / "before.kicad_pcb"
    ).read_bytes()
    assert not (folder / "02/submission.kicad_pcb").exists()
    assert (folder / "03/after.drc.json").is_file()
