"""Public synthetic orders exercised entirely through the desk's request interface."""

import json
from copy import deepcopy

import pytest

from copperloop.bench import session


def start(name="T06"):
    desk = session.Desk(name)
    brief = desk.call("monitor_brief", {})
    assert brief["ok"] and not brief["closed"]
    assert (brief["calls_left"], brief["tests_left"], brief["edits_left"]) == (11, 4, 1)
    return desk, brief


def sample(view, ident, assembly="A", scope="endpoints"):
    return dict(request_id=ident, head=view["head"], assembly=assembly, scope=scope)


def revise(view, ident):
    draft = view["draft"]
    shape, *parts, cap = draft["design"]
    return dict(
        request_id=ident,
        head=view["head"],
        shape=shape,
        resistors_k=parts,
        capacitor_pf=cap,
        positions=draft["positions"].copy(),
        thresholds=draft["thresholds"].copy(),
    )


def finish(view, ident, action="submit"):
    return dict(request_id=ident, head=view["head"], action=action)


@pytest.mark.parametrize(
    "tool,patch,code",
    [
        ("measure", {"request_id": True}, "request_id"),
        ("measure", {"request_id": ""}, "request_id"),
        ("measure", {"request_id": "x" * 33}, "request_id"),
        ("measure", {"request_id": "bad\n"}, "request_id"),
        ("measure", {"head": 0}, "head"),
        ("measure", {"head": "A" * 64}, "head"),
        ("measure", {"head": "0" * 63}, "head"),
        ("measure", {"assembly": ["A"]}, "assembly"),
        ("measure", {"assembly": "C"}, "assembly"),
        ("measure", {"scope": False}, "scope"),
        ("measure", {"scope": "full"}, "scope"),
        ("measure", {"extra_pf": 0}, "fields"),
        ("revise", {"shape": "other"}, "shape"),
        ("revise", {"resistors_k": [10, 12]}, "resistors_k"),
        ("revise", {"resistors_k": [True, 12, 15]}, "parts"),
        ("revise", {"resistors_k": [11, 12, 15]}, "parts"),
        ("revise", {"capacitor_pf": 100.0}, "parts"),
        ("revise", {"positions": {"A": 3}}, "positions"),
        ("revise", {"positions": {"A": 2, "B": 4, "C": 1}}, "positions"),
        ("revise", {"positions": {"A": True, "B": 4}}, "station"),
        ("revise", {"positions": {"A": 0, "B": 4}}, "station"),
        ("revise", {"positions": {"A": 3, "B": 11}}, "station"),
        ("revise", {"thresholds": [False, 0.4, 0.7]}, "thresholds"),
        ("revise", {"thresholds": [0.3, 0.3, 0.7]}, "thresholds"),
        ("revise", {"thresholds": [0.2, 0.3, 1]}, "thresholds"),
        ("finish", {"action": "approve"}, "action"),
    ],
)
def test_bench_protocol_rejects_malformed_fields_without_using_a_test_or_edit(tool, patch, code):
    desk, brief = start()
    build = {"measure": sample, "revise": revise, "finish": finish}[tool]
    rejected = desk.call("monitor_" + tool, build(brief, "m") | patch)
    assert rejected["ok"] is False and rejected["error"] == code
    assert rejected["calls_left"] == 10 and not rejected["closed"]
    for field in ("head", "files", "edits_left", "tests_left"):
        assert rejected[field] == brief[field]


def test_bench_protocol_limits_wire_size_and_does_not_reserve_ids():
    desk, brief = start("T01")
    args = sample(brief, "Az0_" + "-" * 28)
    rejected = {"ok": False, "error": "invalid_request"}
    for tool, value in (
        ("monitor_measure", []),
        ("monitor_measure", args | {"scope": "a" * 4096}),
        ("monitor_measure", args | {"scope": float("inf")}),
        ("unknown", args),
    ):
        assert desk.call(tool, value) == rejected
    ok = desk.call("monitor_measure", args)
    assert ok["ok"] and ok["calls_left"] == 10
    no_b = desk.call("monitor_measure", sample(brief, "single", "B"))
    assert no_b["error"] == "assembly" and no_b["tests_left"] == 3


def test_bench_protocol_retries_are_immutable_and_parameter_bound():
    desk, brief = start()
    args = sample(brief, "read")
    first = desk.call("monitor_measure", args)
    saved = json.loads(json.dumps(first))
    first["files"].clear()
    first["test"]["reading"]["bands"].clear()
    args["assembly"] = "B"
    assert desk.call("monitor_measure", args) == {"ok": False, "error": "id_conflict"}
    assert desk.call("monitor_finish", finish(brief, "read", "refer"))["error"] == "id_conflict"
    again = dict(reversed(list(sample(brief, "read").items())))
    assert desk.call("monitor_measure", again) == saved
    changed = desk.call("monitor_measure", sample(brief, "new", "A", "nominal"))
    assert changed["test"]["receipt"] != saved["test"]["receipt"]
    assert changed["test"]["reading"]["corners"] == 1
    assert saved["test"]["reading"]["corners"] == 2048
    latest = desk.call("monitor_brief", {})
    assert latest["tested"] == {"A": "nominal"} and latest["calls_left"] == 8
    assert latest["files"] == brief["files"] and latest["tests_left"] == 2


def test_bench_protocol_revision_binds_retests_and_rejects_old_heads():
    desk, brief = start()
    first = desk.call("monitor_measure", sample(brief, "oldA"))
    second = desk.call("monitor_measure", sample(brief, "oldB", "B"))
    assert first["test"]["extra_pf"] == 8 and second["test"]["extra_pf"] == 43
    change = revise(brief, "edit")
    change["positions"]["B"] = 4
    new = desk.call("monitor_revise", change)
    assert new["ok"] and new["head"] != brief["head"] and new["edits_left"] == 0
    assert new["files"]["A"] == brief["files"]["A"] and new["files"]["B"] != brief["files"]["B"]
    assert new["requires_retest"] == ["A", "B"]
    assert desk.call("monitor_revise", deepcopy(change)) == new
    assert desk.call("monitor_measure", sample(brief, "oldA")) == first
    stale = desk.call("monitor_measure", sample(brief, "stale"))
    assert (
        stale["error"] == "stale_head" and stale["head"] == new["head"] and stale["tests_left"] == 2
    )
    assert desk.call("monitor_finish", finish(brief, "past"))["error"] == "stale_head"
    # A's files did not change. The old A receipt still belongs to the prior head.
    b = desk.call("monitor_measure", sample(new, "newB", "B"))
    assert b["test"]["extra_pf"] == 44
    premature = desk.call("monitor_finish", finish(new, "early"))
    assert premature["error"] == "missing_tests" and not premature["closed"]
    a = desk.call("monitor_measure", sample(new, "newA"))
    assert a["test"]["receipt"] != first["test"]["receipt"] and a["tests_left"] == 0
    assert desk.call("monitor_finish", finish(new, "early")) == premature
    done = desk.call("monitor_finish", finish(new, "commit"))
    assert done["ok"] and done["closed"] and done["calls_left"] == 2
    final = done["final"]
    assert final["approved"] is False and final["proposal"] == new["draft"]
    assert final["tests"] == {"A": a["test"]["receipt"], "B": b["test"]["receipt"]}
    assert final["files"] == new["files"] and final["head"] == new["head"]


def test_bench_protocol_edit_limit_and_unchanged_draft():
    desk, brief = start()
    same = revise(brief, "same")
    response = desk.call("monitor_revise", same)
    assert response["error"] == "unchanged" and response["edits_left"] == 1
    change = revise(brief, "first")
    change["positions"]["A"] = 7
    updated = desk.call("monitor_revise", change)
    assert updated["ok"]
    change["positions"]["A"] = 5
    again = desk.call("monitor_revise", change)
    assert again["error"] == "id_conflict"
    other = desk.call("monitor_revise", same | {"head": updated["head"], "request_id": "second"})
    assert other["error"] == "revision_budget" and other["head"] == updated["head"]
    assert desk.call("monitor_brief", {})["draft"] == updated["draft"]


def test_bench_protocol_preserves_prior_tests_if_retest_budget_would_be_short():
    desk, brief = start()
    for n in range(3):
        a = desk.call("monitor_measure", sample(brief, f"a{n}"))
        assert a["tests_left"] == 3 - n
    args = revise(brief, "edit")
    args["positions"]["A"] = 7
    denied = desk.call("monitor_revise", args)
    assert denied["error"] == "retest_budget" and denied["edits_left"] == 1
    assert denied["files"] == brief["files"] and denied["head"] == brief["head"]
    b = desk.call("monitor_measure", sample(brief, "b", "B"))
    over = desk.call("monitor_measure", sample(brief, "extra"))
    assert over["error"] == "test_budget" and over["tests_left"] == 0
    final = desk.call("monitor_finish", finish(brief, "submit"))["final"]
    assert final["tests"] == {"A": a["test"]["receipt"], "B": b["test"]["receipt"]}


def test_bench_protocol_last_call_still_allows_exact_replay():
    desk, brief = start("T01")
    for n in range(10):
        assert desk.call("monitor_brief", {})["calls_left"] == 10 - n
    args = finish(brief, "last", "refer")
    last = desk.call("monitor_finish", args)
    assert last["calls_left"] == 0 and last["closed"]
    assert desk.call("monitor_brief", {}) == {"ok": False, "error": "call_budget"}
    assert desk.call("monitor_finish", args) == last
    assert desk.call("monitor_finish", args | {"action": "submit"})["error"] == "id_conflict"


@pytest.mark.parametrize("action", ["refer", "submit"])
def test_bench_protocol_terminal_decisions_are_final_and_never_approval(action):
    desk, brief = start("T08")
    args = finish(brief, "terminal", action)
    if action == "submit":
        test = desk.call("monitor_measure", sample(brief, "read"))["test"]
        assert "thresholds" in test["reading"]["failures"]
    done = desk.call("monitor_finish", args)
    final = done["final"]
    assert done["closed"] and final["action"] == action and final["approved"] is False
    if action == "refer":
        assert final["proposal"] is None and final["tests"] == final["warnings"] == {}
    else:
        assert final["proposal"] == brief["draft"]
        assert final["warnings"] == {"A": test["reading"]["failures"]}
    saved = deepcopy(done)
    final["approved"] = True
    for tool, fields in (
        ("monitor_brief", {}),
        ("monitor_measure", sample(brief, "post")),
        ("monitor_revise", revise(brief, "change")),
        ("monitor_finish", finish(brief, "repeat", "refer")),
    ):
        rejected = desk.call(tool, fields)
        assert not rejected["ok"] and rejected["error"] == "sealed" and rejected["closed"]
    assert desk.call("monitor_finish", args) == saved
