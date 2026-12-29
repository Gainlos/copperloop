import asyncio
import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from copperloop.cli import main
from copperloop.eco import planner, study
from copperloop.eco.dataset import ORDERS
from copperloop.eco.geometry_report import audit
from copperloop.eco.geometry_study import ARMS, collect, options, validate_checks
from copperloop.eco.preflight import conflicts, forward_terminal, geometry

DOC = Path(__file__).resolve().parents[1] / "docs/eco/preflight"


def archive():
    return json.loads((DOC / "summary.json").read_bytes())


@pytest.mark.parametrize(
    "end,valid",
    [
        ((2, 2), True),
        ((2, 2.000001), False),
        ((0, 0), False),
        ((1, 1), False),
        ((0.8, 0.8), False),
        ((-2, -2), False),
        ((1, 2), False),
    ],
)
def test_direction_and_segment_order(end, valid):
    for a, b in (((0, 0), (1, 1)), ((1, 1), (0, 0))):
        assert forward_terminal(dict(start=a, end=b), (1, 1), end) is valid
    assert not forward_terminal(dict(start=(0, 0), end=(0.5, 0.5)), (1, 1), end)


def test_frozen_and_lock_are_different():
    views = json.loads((DOC.parent / "study/summary.json").read_bytes())["cases"]
    for key in ("E04", "E07", "E09"):
        view = views[key]["observation"]
        before = deepcopy(view)
        f = geometry(view)
        assert f["frozen_pad_loses_contact"] == (key != "E09")
        review = dict(review_net=view["frozen_net"], edits=[])
        assert bool(conflicts(f, review)) == (key == "E09")
        assert view == before
    view = views["E03"]["observation"]
    anode = "Net-(D1-A)"
    f = geometry(view)
    assert f["nets"][anode]["terminal_extends_straight"]
    assert not f["nets"][anode]["extension_changes_locked_segment"]
    assert f["nets"][anode]["contains_locked_segment"]
    edits = [dict(net=n, action="reroute") for n in view["nets"]]
    assert conflicts(f, dict(review_net=None, edits=edits)) == {anode: ["locked_edit"]}


def test_no_diagnostic_leak():
    assert (
        options("optional")["instructions"].replace("you may call", "you must call")
        == options("required")["instructions"]
    )
    assert all(options(a)["diagnostics"] for a in ARMS)
    assert "check_eco_geometry" not in options("off")["instructions"]


@pytest.mark.parametrize(
    "arm,after",
    [("off", None), ("optional", None), ("optional", 0), ("optional", 1), ("required", 0)],
)
def test_real_mcp_gating(tmp_path, monkeypatch, arm, after):
    # Drive the MCP server with archived E09 grades and an offline tool-calling model.
    row = json.loads((DOC.parent / "agent/summary.json").read_bytes())["rows"][-1]
    view = row["observation"]
    planner.write(tmp_path / "observation.json", view)
    offered = []

    def step(messages, info):
        replies = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        available = {t.name for t in info.function_tools}
        offered.append(available)
        n = sum(p.tool_name == "submit_eco" for p in replies)
        checked = any(p.tool_name == "check_eco_geometry" for p in replies)
        if not replies:
            part = ToolCallPart("inspect_eco", {})
        elif n == 3:
            part = TextPart("Done")
        elif after == n and not checked:
            part = ToolCallPart("check_eco_geometry", {})
        else:
            part = ToolCallPart("submit_eco", {"decision": row["attempts"][n]["decision"]})
        return ModelResponse(parts=[part])

    def measure(before, order, choice, path):
        path.mkdir()
        return row["attempts"][int(path.name) - 1]

    monkeypatch.setattr(planner, "measure", measure)
    attempts, error, _ = asyncio.run(
        planner.execute(tmp_path, None, ORDERS["E09"], view, FunctionModel(step), **options(arm))
    )
    assert error is None and attempts == row["attempts"]
    assert offered[0] == {"inspect_eco"} and offered[-1] == set()
    assert (
        offered[1]
        == {
            "off": {"submit_eco"},
            "required": {"check_eco_geometry"},
            "optional": {"check_eco_geometry", "submit_eco"},
        }[arm]
    )
    trace = json.loads((tmp_path / "trace.json").read_bytes())
    checks = collect(trace, view, arm, attempts)
    if after is None:
        assert not checks
    else:
        assert checks == [dict(after=after, facts=geometry(view))]
        assert offered[after + 2] == {"submit_eco"}


def test_boundaries_and_checks():
    case = json.loads((DOC.parent / "agent/summary.json").read_bytes())["rows"][-1]
    view = case["observation"]
    check = dict(after=0, facts=geometry(view))
    for arm, checks in [
        ("off", [check]),
        ("required", []),
        ("optional", [check, check]),
        ("required", [dict(check, after=1)]),
        ("optional", [dict(check, after=3)]),
    ]:
        with pytest.raises(ValueError):
            validate_checks(arm, checks, view, case["attempts"])
    with pytest.raises(ValueError):
        validate_checks("optional", [dict(check, after=1)], view, case["attempts"][-1:])
    validate_checks("required", [], view, [])


def test_study_report_no_api(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "live_model", lambda *args, **kw: pytest.fail("Unexpected model"))
    data = archive()
    stats = audit(data)
    assert len(data["rows"]) == 108
    assert stats == json.loads((DOC / "statistics.json").read_bytes())
    for arm, s in stats["arms"].items():
        assert s["early"] + s["late"] + s["skipped"] == s["n"] == 36
        assert s["after_check_conflicts"] <= s["after_check"] <= s["submissions"]
        assert s["clean_passed"] <= s["passed"]
        if arm == "off":
            assert s["checked"] == s["after_check"] == 0
    assert main(["eco", "report", str(DOC / "summary.json"), "--out", str(tmp_path)]) == 0
    html = next(tmp_path.glob("bench-*/index.html")).read_text()
    assert "__STUDY_CSS__" not in html and "__DATA__" not in html
    assert "check_eco_geometry" in html


@pytest.mark.parametrize("field", ["count", "fact", "schedule", "gate", "reply", "policy"])
def test_altered_geometry_evidence(field):
    d = archive()
    r = next(r for r in d["rows"] if r["arm"] == "required" and r["attempts"] and not r["error"])
    if field == "count":
        r["usage"]["tool_calls"] += 1
    elif field == "fact":
        facts = r["checks"][0]["facts"]
        facts["frozen_pad_loses_contact"] = not facts["frozen_pad_loses_contact"]
    elif field == "schedule":
        d["rows"].pop()
    elif field == "gate":
        r["checks"].clear()
    elif field == "reply":
        r["replies"][0]["remaining"] = 100
    elif field == "policy":
        d["design"]["policies"]["off"]["preflight"] = "optional"
    with pytest.raises(ValueError):
        audit(d)


def test_session_errors_keep_grades_and_check_counts():
    data = archive()
    stats = audit(data)["arms"]
    for row in data["rows"]:
        if row["error"] == "NoSubmission":
            assert not row["attempts"] and row["checks"][0]["after"] == 0
            row["checks"].clear()
            with pytest.raises(ValueError, match="completed ECO tools"):
                audit(data)
            break
    else:
        pytest.fail("Expected the archived no-submission session")
    assert stats["optional"]["passed"] == stats["optional"]["clean_passed"] + 1
    assert stats["required"]["passed"] == stats["required"]["clean_passed"]


def test_contact_does_not_guarantee_a_valid_route():
    data = archive()
    facts = geometry(data["cases"]["E09"]["observation"])
    assert all(f["moved_pad_touches_old_copper"] for f in facts["nets"].values())
    keeps = [
        t
        for row in data["rows"]
        if row["case"] == "E09"
        for t in row["attempts"]
        if [e["action"] for e in t["decision"]["edits"]] == ["keep", "keep"]
    ]
    assert keeps
    for t in keeps:
        assert not conflicts(facts, t["decision"])
        assert not t["grade"]["checks"]["route_geometry"]
