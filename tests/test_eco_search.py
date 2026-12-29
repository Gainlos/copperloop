import asyncio
import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from copperloop.cli import main
from copperloop.eco.paired import planner, runner, search, study
from copperloop.eco.paired.orders import LIMIT, Proposal
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

DOC = Path(__file__).resolve().parents[1] / "docs/eco/search"


def archive():
    return json.loads((DOC / "summary.json").read_bytes())


def test_public_inputs_and_reproducible_report(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        pytest.fail("offline report must not execute board or model tools")

    monkeypatch.setattr(study, "live_model", unavailable)
    monkeypatch.setattr(planner, "measure", unavailable)
    monkeypatch.setattr(planner, "probe", unavailable)
    monkeypatch.setattr(runner, "CONTROLS", {})
    data = archive()
    old = json.loads((DOC.parent / "paired/summary.json").read_bytes())
    assert data["view"] == old["cases"]["E10"]
    assert data["design"]["instructions"]["cold"] == old["design"]["cold"]
    assert LIMIT == data["view"]["order"]["limit"] == 4
    assert main(["eco", "report", str(DOC / "summary.json"), "--out", str(tmp_path)]) == 0
    page = next(tmp_path.glob("bench-*/index.html")).read_text()
    assert all(
        tag not in page for tag in ("__DATA__", "__PAIR_PLOT__", "__STUDY_CSS__", "__PAIR_STYLE__")
    )
    payload = json.loads(
        page.split('id="report-data" type="application/json">')[1].split("</script>")[0]
    )
    assert payload.pop("stats") == json.loads((DOC / "statistics.json").read_bytes())
    assert payload == data


def test_search_responds_to_geometry_without_cases_or_grades():
    v = archive()["view"]
    initial = search.shortlist(v, "B")
    assert initial["screened"] >= initial["eligible"] > 6
    assert len(initial["choices"]) == 6
    for c in initial["choices"]:
        Proposal(a=c["a"], b=c["b"], order=c["longest_first"])
    v["order"].update(id="unrelated", board="unknown", source="other")
    assert search.shortlist(v, "B") == initial
    v["fixed_length_mm"][2] += 1.25
    assert search.shortlist(v, "B")["choices"] != initial["choices"]


def test_learn_fixed_conflict_only_for_responsible_part():
    v = archive()["view"]
    p = dict(a=[1, 1], b=[2, 2])
    batch = dict(sites=[p], reply=dict(placement_problems=[{"overlaps": [["R1", "R2"]]}]))
    assert search.placement_memory(v, batch, []) == (set(), set())
    result = dict(stage="placement", problems=dict(overlaps=[["R1", "U3"]]), remaining=3)
    blocked, _ = search.placement_memory(v, batch, [(p, result)])
    assert blocked == {(0, (1, 1))}
    result["remaining"] = 0
    assert search.next_hint(v, batch, [(p, result)]) is None


def test_promote_blocked_net_or_move():
    v = archive()["view"]
    batch = archive()["rows"][0]["probes"][0]
    site = batch["sites"][0]
    p = dict(**site, order=[3, 4, 1, 2])
    reply = dict(stage="routing", failed_net=1, blocking_indices=[3], remaining=3)
    priority = search.next_hint(v, batch, [(p, reply)])
    assert priority["proposal"] == dict(**site, order=[1, 3, 4, 2])
    move = search.next_hint(v, batch, [(p, dict(reply, blocking_indices=[]))])
    assert move["proposal"]["a"] != p["a"]


@pytest.mark.parametrize(
    "field",
    [
        "goal",
        "estimate",
        "batch",
        "budget",
        "score",
        "proposal",
        "advice",
        "tool",
        "prompt",
        "missing",
        "postpass",
    ],
)
def test_reject_tampering(field):
    data = archive()
    r = data["rows"][0]
    probe = r["probes"][0]
    if field == "goal":
        probe["search"]["goal"] = "B"
    if field == "estimate":
        probe["search"]["choices"][0]["estimate_mm"][1] += 1
    if field == "batch":
        probe["sites"].reverse()
    if field == "budget":
        r["usage"]["requests"] = 8
    if field == "score":
        r["attempts"][-1]["grade"]["score"] += 0.1
    if field == "proposal":
        r["attempts"][0]["proposal"]["order"].reverse()
    if field == "advice":
        r["replies"][0]["advice"]["correction_mm"][0] += 1
    if field == "tool":
        r["events"].pop()
    if field == "prompt":
        data["design"]["instructions"]["adaptive"] += "secret example"
    if field == "missing":
        data["rows"].pop(0)
    if field == "postpass":
        r["attempts"].append(deepcopy(r["attempts"][0]))
    with pytest.raises(ValueError):
        study.audit(data)


@pytest.mark.parametrize("policy", ["static", "adaptive"])
def test_agent_can_override_and_exhaust_four_slots(policy, monkeypatch, tmp_path):
    view = archive()["view"]
    submitted = []
    probes = []

    def probe(root, order, sites):
        probes.append(len(sites))
        return dict(placement_problems=[{} for s in sites])

    def measure(root, before, order, folder, proposal):
        submitted.append(proposal)
        return dict(
            proposal=proposal.model_dump(),
            failure=dict(stage="placement", problems={"fixture": [["R1", 1]]}),
            grade=None,
        )

    def step(messages, info):
        names = [t.name for t in info.function_tools]
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            assert names == ["inspect_pair"]
            part = ToolCallPart("inspect_pair", {})
        elif len(replies) == 1:
            assert replies[0] == view and names == ["search_pair"]
            part = ToolCallPart("search_pair", {"goal": "neutral"})
        elif len(replies) < 6:
            assert names == ["submit_pair"]
            if len(replies) > 2:
                assert ("advice" in replies[-1]) == (policy == "adaptive")
            p = dict(a=[len(replies), 1], b=[1, 1], order=[4, 2, 3, 1])
            part = ToolCallPart("submit_pair", {"proposal": p})
        else:
            assert not names and replies[-1]["remaining"] == 0 and "advice" not in replies[-1]
            part = TextPart("Done.")
        return ModelResponse(parts=[part])

    monkeypatch.setattr(planner, "measure", measure)
    monkeypatch.setattr(planner, "probe", probe)
    monkeypatch.setattr(planner, "read_board", lambda _: None)
    r = asyncio.run(planner.execute(tmp_path, None, view, FunctionModel(step), policy=policy))
    assert r["error"] is None
    assert probes == [6] and [p.a for p in submitted] == [[n, 1] for n in range(2, 6)]
    assert len(r["attempts"]) == 4
    assert r["usage"]["requests"] == 7 and r["usage"]["tool_calls"] == 6


def test_physical_control_matches_record(tmp_path):
    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / "rp2040" / PLACEMENT_SOURCES["rp2040"]["commit"]).exists()
    ):
        pytest.skip("Requires KiCad and the pinned RP2040 source")
    before, view = runner.export(tmp_path / "src", study.ORDER, DEFAULT_CACHE)
    row = archive()["rows"][0]
    assert view == archive()["view"]
    result = study.session(before.parent, "solver", 1, study.GOALS[0], None, False)
    assert result["attempts"] == row["attempts"]
    assert result["replies"] == row["replies"]
    assert result["attempts"][-1]["grade"]["passed"]
    assert len(result["attempts"]) <= 4
    assert not list(before.parent.glob("**/controls"))


def test_handoff_uses_only_goal_and_first_proposal():
    data = archive()
    starts = list(study.seeds(data))
    assert len(starts) == len(data["handoff"]) == 4
    for r in data["rows"]:
        if r["arm"] == "adaptive":
            del r["replies"], r["events"], r["usage"]
            r["attempts"] = [{"proposal": r["attempts"][0]["proposal"]}]
            r["probes"] = [{"search": {"goal": r["probes"][0]["search"]["goal"]}}]
    assert list(study.seeds(data)) == starts


@pytest.mark.parametrize("alter", ["parent", "missing", "order", "usage"])
def test_handoff_rejects_changed_evidence(alter):
    data = archive()
    rows = data["handoff"]
    if alter == "parent":
        rows[0]["attempts"][0]["proposal"]["order"].reverse()
    elif alter == "missing":
        rows.pop()
    elif alter == "order":
        rows.reverse()
    else:
        rows[-1]["usage"]["input_tokens"] = 1
    with pytest.raises(ValueError):
        study.audit(data)
