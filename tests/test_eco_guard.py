import asyncio
import json
from copy import deepcopy
from itertools import permutations, product
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from copperloop.cli import main
from copperloop.eco import planner, study
from copperloop.eco.dataset import ORDERS
from copperloop.eco.geometry_study import collect
from copperloop.eco.guard import REJECTED, action_space, decision_schema, rejection
from copperloop.eco.guard_report import audit, summarize_guard
from copperloop.eco.guard_study import ARMS, options
from copperloop.eco.handoff import ORIGINS, fixture
from copperloop.eco.preflight import conflicts, geometry

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(name):
    return json.loads((DOC / name / "summary.json").read_bytes())


@pytest.mark.parametrize("policy", ARMS)
def test_common_model_with_two_bad_proposals(policy, tmp_path, monkeypatch):
    row = archive("agent")["rows"][-1]
    view = row["observation"]
    planner.write(tmp_path / "observation.json", view)
    calls = []
    feedback = []

    def step(messages, info):
        replies = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        tools = {t.name: t for t in info.function_tools}
        if len(replies) < 2:
            name = ("inspect_eco", "check_eco_geometry")[len(replies)]
            assert set(tools) == {name}
            return ModelResponse(parts=[ToolCallPart(name, {})])
        if len(replies) > 2:
            feedback.append(replies[-1].content)
        if len(replies) == 5:
            assert not tools
            return ModelResponse(parts=[TextPart("Done")])
        assert set(tools) == {"submit_eco"}
        schema = tools["submit_eco"].parameters_json_schema["properties"]["decision"]
        if policy == "mask":
            assert schema == decision_schema(geometry(view))
        else:
            assert "anyOf" not in schema.get("properties", {}).get("edits", {}).get("items", {})
        # A client can still send actions outside the advertised domain.
        proposal = row["attempts"][len(replies) - 2]["decision"]
        return ModelResponse(parts=[ToolCallPart("submit_eco", {"decision": proposal})])

    def measure(before, order, choice, path):
        calls.append(int(path.name))
        path.mkdir()
        return row["attempts"][calls[-1] - 1]

    monkeypatch.setattr(planner, "measure", measure)
    attempts, error, usage = asyncio.run(
        planner.execute(tmp_path, None, ORDERS["E09"], view, FunctionModel(step), **options(policy))
    )
    assert error is None, error
    assert usage["tool_calls"] == 5
    assert [t["decision"] for t in attempts] == [t["decision"] for t in row["attempts"]]
    assert [r["remaining"] for r in feedback] == [2, 1, 0]
    assert feedback[-1]["passed"]
    assert calls == ([1, 2, 3] if policy == "facts" else [3])
    if policy != "facts":
        assert [r["issue"] for r in feedback[:2]] == [REJECTED, REJECTED]
        assert feedback[0]["conflicts"] == {"Net-(D1-A)": ["unsupported_review"]}
        assert feedback[1]["conflicts"] == {"/LED": ["not_forward"]}
        assert not feedback[0]["executed"]
    trace = json.loads((tmp_path / "trace.json").read_bytes())
    assert collect(trace, view, "required", attempts)[0]["after"] == 0


def test_domain_depends_on_geometry_and_preserves_choices():
    cases = archive("preflight")["cases"]
    facts = {k: geometry(v["observation"]) for k, v in cases.items()}
    assert action_space(facts["E03"])["nets"]["Net-(D1-A)"] == ["extend"]
    assert action_space(facts["E09"]) == dict(
        nets={"/LED": ["keep", "reroute"], "Net-(D1-A)": ["keep"]}, reviews=[]
    )
    for key in ("E04", "E07"):
        schema = decision_schema(facts[key])
        assert schema["required"] == ["review_net"]
        assert schema["properties"]["edits"]["maxItems"] == 0
        assert schema["properties"]["review_net"]["enum"] == [cases[key]["order"]["frozen_net"]]
    assert len({options(arm)["instructions"] for arm in ARMS}) == 1


def test_schema_matches_gate_for_every_ordered_two_net_edit_and_review():
    for case in archive("guard")["cases"].values():
        facts = geometry(case["observation"])
        schema = decision_schema(facts)
        Draft202012Validator.check_schema(schema)
        check = Draft202012Validator(schema)
        decisions = [dict(review_net=n, edits=[]) for n in facts["nets"]]
        for a, b in permutations(facts["nets"]):
            for x, y in product(("keep", "extend", "reroute"), repeat=2):
                decisions.append(
                    dict(review_net=None, edits=[dict(net=a, action=x), dict(net=b, action=y)])
                )
        for d in decisions:
            assert check.is_valid(d) == (rejection("mask", facts, d) is None)
            assert rejection("intercept", facts, d) == rejection("mask", facts, d)
            assert rejection("facts", facts, d) is None


@pytest.mark.parametrize(
    "name,total,stopped,passing", [("study", 288, 156, 113), ("preflight", 152, 45, 100)]
)
def test_retrospective_guard(name, total, stopped, passing):
    data = archive(name)
    facts = {k: geometry(v["observation"]) for k, v in data["cases"].items()}
    count = blocked = accepted = 0
    for row in data["rows"]:
        for t in row["attempts"]:
            count += 1
            flag = rejection("intercept", facts[row["case"]], t["decision"])
            if flag:
                assert not (t["grade"] or {}).get("passed")
                blocked += 1
            accepted += (t["grade"] or {}).get("passed", False)
    assert (count, blocked, accepted) == (total, stopped, passing)


@pytest.mark.parametrize("name,size", [("guard", 108), ("guard/repair", 30)])
def test_offline_reports(name, size, tmp_path, monkeypatch):
    monkeypatch.setattr(study, "live_model", lambda *args, **kw: pytest.fail("Unexpected model"))
    data = archive(name)
    stats = audit(data)
    assert stats == json.loads((DOC / name / "statistics.json").read_bytes())
    assert len(data["rows"]) == size
    for arm, s in stats["arms"].items():
        assert s["checked"] == s["early"] == s["n"] == size // 3
        assert s["blocked"] + s["graded"] + s["build_failures"] == s["submissions"]
        assert s["blocked"] == (0 if arm == "facts" else s["flagged"])
        assert (
            s["next_pass"]
            <= s["next_legal"]
            <= s["next_submitted"]
            <= s["correction_opportunities"]
            <= s["blocked"]
        )
    assert main(["eco", "report", str(DOC / name / "summary.json"), "--out", str(tmp_path)]) == 0
    html = next(tmp_path.glob("bench-*/index.html")).read_text()
    assert "geometry_rejected" in html and "__DATA__" not in html and "__STUDY_CSS__" not in html


def test_handoffs_pin_decisions_but_recompute_feedback():
    old = archive("preflight")
    repair = archive("guard/repair")
    assert repair["design"]["limit"] == 2
    for k, (arm, r, i, _) in ORIGINS.items():
        row = next(x for x in old["rows"] if (x["case"], x["arm"], x["repeat"]) == (k, arm, r))
        original = row["attempts"][i - 1]
        assert original["decision"] == fixture(k).model_dump(mode="json")
        history = repair["cases"][k]["handoffs"]
        assert history["facts"]["trial"] == original
        assert history["intercept"] == history["mask"]
        assert history["mask"]["reply"]["issue"] == REJECTED
        for v in history.values():
            assert v["trial"]["decision"] == original["decision"]
            assert v["reply"]["remaining"] == 2
    assert "handoffs" not in archive("guard")["design"]


@pytest.mark.parametrize(
    "change",
    [
        "response",
        "remove",
        "wrong_net",
        "allow",
        "mask",
        "budget",
        "seed",
        "source",
        "offset",
        "missing",
    ],
)
def test_tampered_guard(change):
    if change in ("seed", "source", "offset", "missing"):
        data = archive("guard/repair")
        if change == "seed":
            data["cases"]["E03"]["handoffs"]["facts"]["trial"]["decision"]["edits"].reverse()
        elif change == "source":
            data["design"]["handoffs"]["E01"]["source"]["proposal"] += 1
        elif change == "offset":
            row = next(r for r in data["rows"] if len(r["attempts"]) > 1)
            row["replies"][0]["remaining"] = 2
        else:
            del data["cases"]["E09"]["handoffs"]["mask"]
    else:
        data = archive("guard")
        row = next(
            r
            for r in data["rows"]
            if r["arm"] == "intercept" and r["attempts"][0]["issue"] == REJECTED
        )
        if change == "response":
            row["replies"][0]["executed"] = True
        elif change == "remove":
            row["attempts"].pop(0)
            row["replies"].pop(0)
        elif change == "wrong_net":
            row["attempts"][0]["conflicts"] = {}
        elif change == "allow":
            row["attempts"][0]["issue"] = None
        elif change == "mask":
            data["design"]["policies"]["mask"]["policy"] = "intercept"
        else:
            data["design"]["blocked_cost"] = 0
    with pytest.raises(ValueError):
        audit(data)


def test_last_block_is_not_a_correction_opportunity():
    data = archive("guard")
    row = deepcopy(
        next(
            r
            for r in data["rows"]
            if r["arm"] == "intercept" and r["attempts"][0]["issue"] == REJECTED
        )
    )
    facts = geometry(data["cases"][row["case"]]["observation"])
    assert conflicts(facts, row["attempts"][0]["decision"])
    row["attempts"] = row["attempts"][:1]
    row["replies"][0]["remaining"] = 0
    result = summarize_guard([row], {row["case"]: facts})
    assert result["blocked"] == 1
    assert result["correction_opportunities"] == result["next_legal"] == 0
