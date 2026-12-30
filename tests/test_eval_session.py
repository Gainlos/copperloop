"""Exercise the evaluation session with real in-process MCP and synthetic geometry."""

import asyncio
import json

import pytest

from copperloop.evaluation import session as eval_session
from copperloop.evaluation.session import LIMITS, instruction, parse_action
from copperloop.evaluation.spatial import inspect, solve

ALLOWED_ERROR = {
    "error": "Use an allowed action. Inspect both maps before requesting a suggestion."
}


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
        "witness": {"private": "SECRET-WITNESS"},
    }


@pytest.fixture
def view():
    return make_view()


def action(tool, **args):
    return json.dumps({"tool": tool, **args}, separators=(",", ":"))


def answer(text, input_tokens=10, output_tokens=2):
    return {
        "text": text,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }


def trial(passed=False, outcome="projection", checks=None, metrics=None):
    value = {"passed": passed, "outcome": outcome, "points": [], "metrics": metrics}
    if checks is not None:
        value["checks"] = checks
    return value


def rejected(outcome="projection", metrics=None):
    return trial(
        outcome=outcome,
        checks={"chain": True, "window": False},
        metrics=metrics or {"length_mm": 3.0, "gap_mm": 2.0},
    )


def passed(metrics=None):
    return trial(
        passed=True,
        outcome="passed",
        checks={"chain": True, "reference": True},
        metrics=metrics or {"length_mm": 1.5, "gap_mm": 0.0},
    )


class FakeModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.histories = []
        self.options = []

    def complete(self, history, *, max_tokens, timeout):
        self.histories.append([dict(message) for message in history])
        self.options.append({"max_tokens": max_tokens, "timeout": timeout})
        assert self.responses, "unexpected model call"
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        if isinstance(response, str):
            return answer(response)
        return response


class SubmitStub:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, board, waypoints, folder):
        folder.mkdir(parents=True)
        self.calls.append({"board": board, "waypoints": waypoints, "folder": folder})
        assert self.outcomes, "unexpected submission"
        return self.outcomes.pop(0)


def run(tmp_path, view, arm, regime, model):
    schedule = {"arm": arm, "regime": regime}
    board = object()
    result = asyncio.run(eval_session.session(board, view, schedule, tmp_path / "run", model))
    return board, result


def prompt_parts(history):
    prompt, payload = history[0]["content"].rsplit("\n", 1)
    return prompt, json.loads(payload)


def test_parse_action_valid_and_invalid():
    for area in ("reference", "blocked", "both"):
        assert parse_action(json.dumps({"tool": "inspect_window", "area": area})) == (
            "inspect_window",
            {"area": area},
        )
    assert parse_action('```json\n{"tool":"inspect_window","area":"both"}\n```') == (
        "inspect_window",
        {"area": "both"},
    )
    assert parse_action('{"tool":"propose_route"}') == ("propose_route", {})
    assert parse_action('{"tool":"submit","waypoints":[]}') == (
        "submit",
        {"waypoints": []},
    )
    assert parse_action('{"tool":"submit","waypoints":[[0.5,1],[2,3.25]]}') == (
        "submit",
        {"waypoints": [[0.5, 1.0], [2.0, 3.25]]},
    )
    ten = [[float(i), 0] for i in range(10)]
    tool, args = parse_action(json.dumps({"tool": "submit", "waypoints": ten}))
    assert tool == "submit" and len(args["waypoints"]) == 10

    bad = [
        "",
        "not json",
        "[]",
        "null",
        "1",
        '{"area":"both"}',
        '{"tool":"unknown"}',
        '{"tool":"inspect_window"}',
        '{"tool":"inspect_window","area":"all"}',
        '{"tool":"inspect_window","area":"both","extra":1}',
        '{"tool":"propose_route","extra":1}',
        '{"tool":"submit"}',
        '{"tool":"submit","waypoints":[[1,2]],"extra":1}',
        '{"tool":"submit","waypoints":[[1,2,3]]}',
        '{"tool":"submit","waypoints":[["1",2]]}',
        '{"tool":"submit","waypoints":[[true,0]]}',
        '{"tool":"submit","waypoints":[[NaN,0]]}',
        '{"tool":"submit","waypoints":[[Infinity,0]]}',
        '{"tool":"submit","waypoints":[[10000,0]]}',
        '{"tool":"submit","waypoints":[[-10000,0]]}',
        json.dumps({"tool": "submit", "waypoints": [[i, 0] for i in range(11)]}),
    ]
    for text in bad:
        assert parse_action(text) == ("invalid", {}), text


def test_direct_first_prompt_contains_only_public_data_and_stops_on_pass(
    view, tmp_path, monkeypatch
):
    model = FakeModel([answer(action("submit", waypoints=[]), 25, 5)])
    stub = SubmitStub(passed())
    monkeypatch.setattr(eval_session, "submit", stub)

    board, result = run(tmp_path, view, "agent", "direct", model)

    prompt, payload = prompt_parts(model.histories[0])
    assert payload == {
        **view["brief"],
        "reference": view["reference"],
        "blocked": view["blocked"],
    }
    assert "SECRET-WITNESS" not in model.histories[0][0]["content"]
    assert "witness" not in payload
    assert "Use inspect_window to obtain maps yourself." not in prompt
    assert "propose_route" not in prompt
    assert model.options == [
        {
            "max_tokens": LIMITS["output_per_request"],
            "timeout": LIMITS["timeout_s"],
        }
    ]
    assert result["status"] == "passed"
    assert result["runtime"] is None
    assert result["submissions"] == 1 and len(result["attempts"]) == 1
    assert result["attempts"][0]["passed"]
    assert result["input_tokens"] == 25 and result["output_tokens"] == 5
    assert len(result["events"]) == 1
    assert result["events"][0]["tool"] == "submit"
    assert result["events"][0]["reply"] == {
        "outcome": "passed",
        "metrics": {"length_mm": 1.5, "gap_mm": 0.0},
        "failed": [],
    }
    assert stub.calls == [{"board": board, "waypoints": [], "folder": tmp_path / "run" / "01"}]
    assert isinstance(result["elapsed_s"], float) and result["elapsed_s"] >= 0


def test_mcp_inspect_window_token_accounting_and_submit(view, tmp_path, monkeypatch):
    model = FakeModel(
        [
            answer(action("inspect_window", area="both"), 100, 20),
            answer(action("submit", waypoints=[[0.0, 1.0]]), 50, 5),
        ]
    )
    stub = SubmitStub(passed(metrics={"length_mm": 2.0, "gap_mm": 0.25}))
    monkeypatch.setattr(eval_session, "submit", stub)

    board, result = run(tmp_path, view, "agent", "mcp", model)

    prompt, payload = prompt_parts(model.histories[0])
    assert payload == view["brief"]
    assert "SECRET-WITNESS" not in model.histories[0][0]["content"]
    assert "Use inspect_window to obtain maps yourself." in prompt
    assert "propose_route" not in prompt

    assert [event["tool"] for event in result["events"]] == ["inspect_window", "submit"]
    inspect_event, submit_event = result["events"]
    assert inspect_event["args"] == {"area": "both"}
    assert inspect_event["reply"] == inspect(view, "both")
    assert inspect_event["input_tokens"] == 100 and inspect_event["output_tokens"] == 20
    assert submit_event["args"] == {"waypoints": [[0.0, 1.0]]}
    assert submit_event["input_tokens"] == 50 and submit_event["output_tokens"] == 5
    assert submit_event["reply"] == {
        "outcome": "passed",
        "metrics": {"length_mm": 2.0, "gap_mm": 0.25},
        "failed": [],
    }
    assert result["input_tokens"] == 150
    assert result["output_tokens"] == 25
    assert result["status"] == "passed"
    assert result["submissions"] == 1
    assert len(model.histories) == 2
    assert [m["role"] for m in model.histories[1]] == ["user", "assistant", "user"]
    assert json.loads(model.histories[1][1]["content"]) == {
        "tool": "inspect_window",
        "area": "both",
    }
    assert json.loads(model.histories[1][2]["content"]) == inspect(view, "both")
    assert stub.calls == [
        {
            "board": board,
            "waypoints": [[0.0, 1.0]],
            "folder": tmp_path / "run" / "01",
        }
    ]


def test_standalone_agent_cannot_use_solver_proposal(view, tmp_path, monkeypatch):
    model = FakeModel(
        [
            answer(action("propose_route"), 8, 1),
            answer(action("submit", waypoints=[]), 12, 3),
        ]
    )
    stub = SubmitStub(passed())
    monkeypatch.setattr(eval_session, "submit", stub)

    _, result = run(tmp_path, view, "agent", "direct", model)

    assert [event["tool"] for event in result["events"]] == ["propose_route", "submit"]
    assert result["events"][0]["args"] == {}
    assert result["events"][0]["reply"] == ALLOWED_ERROR
    assert result["events"][0]["input_tokens"] == 8
    assert result["status"] == "passed"
    assert result["submissions"] == 1
    assert result["input_tokens"] == 20 and result["output_tokens"] == 4
    assert len(stub.calls) == 1


def test_hybrid_mcp_inspect_propose_then_submit(view, tmp_path, monkeypatch):
    model = FakeModel(
        [
            answer(action("propose_route"), 10, 1),
            answer(action("inspect_window", area="both"), 20, 2),
            answer(action("propose_route"), 30, 3),
            answer(action("submit", waypoints=solve(view)), 40, 4),
        ]
    )
    stub = SubmitStub(passed())
    monkeypatch.setattr(eval_session, "submit", stub)

    board, result = run(tmp_path, view, "hybrid", "mcp", model)

    prompt, payload = prompt_parts(model.histories[0])
    assert payload == view["brief"]
    assert '"tool":"propose_route"' in instruction("hybrid", "mcp")
    assert "Use inspect_window to obtain maps yourself." in prompt
    assert [event["tool"] for event in result["events"]] == [
        "propose_route",
        "inspect_window",
        "propose_route",
        "submit",
    ]
    assert result["events"][0]["reply"] == ALLOWED_ERROR
    assert result["events"][1]["reply"] == inspect(view, "both")
    assert result["events"][2]["args"] == {}
    assert result["events"][2]["reply"] == {"waypoints": solve(view)}
    assert result["status"] == "passed"
    assert result["submissions"] == 1
    assert result["input_tokens"] == 100
    assert result["output_tokens"] == 10
    assert stub.calls == [
        {
            "board": board,
            "waypoints": solve(view),
            "folder": tmp_path / "run" / "01",
        }
    ]


def test_invalid_action_and_rejected_submission_then_pass(view, tmp_path, monkeypatch):
    model = FakeModel(
        [
            answer("not-json", 11, 1),
            answer(action("submit", waypoints=[[0.5, 0.5]]), 12, 2),
            answer(action("submit", waypoints=[[0.0, 1.0]]), 13, 3),
        ]
    )
    stub = SubmitStub(
        trial(outcome="invalid"),
        passed(metrics={"length_mm": 1.0, "gap_mm": 0.0}),
    )
    monkeypatch.setattr(eval_session, "submit", stub)

    _, result = run(tmp_path, view, "agent", "direct", model)

    assert [event["tool"] for event in result["events"]] == ["invalid", "submit", "submit"]
    assert result["events"][0]["args"] == {}
    assert result["events"][0]["reply"] == ALLOWED_ERROR
    assert result["events"][0]["input_tokens"] == 11
    assert result["events"][1]["reply"] == {
        "outcome": "invalid",
        "metrics": None,
        "failed": [],
    }
    assert result["events"][2]["reply"]["outcome"] == "passed"
    assert [attempt["outcome"] for attempt in result["attempts"]] == ["invalid", "passed"]
    assert result["submissions"] == 2
    assert result["status"] == "passed"
    assert result["input_tokens"] == 36 and result["output_tokens"] == 6
    assert [call["folder"].name for call in stub.calls] == ["01", "02"]


def test_runtime_error_after_one_rejected_submission(view, tmp_path, monkeypatch):
    problems = "RedEDA " + "x" * 200
    model = FakeModel(
        [
            answer(action("submit", waypoints=[[1.0, 0.5]]), 70, 7),
            RuntimeError(problems),
        ]
    )
    failure = rejected(metrics={"length_mm": 3.0, "gap_mm": 2.0})
    stub = SubmitStub(failure)
    monkeypatch.setattr(eval_session, "submit", stub)

    _, result = run(tmp_path, view, "agent", "direct", model)

    assert result["status"] == "runtime_error"
    assert result["runtime"] == problems[:100]
    assert result["attempts"] == [failure]
    assert result["submissions"] == 1
    assert len(result["events"]) == 1
    assert result["events"][0]["reply"] == {
        "outcome": "projection",
        "metrics": {"length_mm": 3.0, "gap_mm": 2.0},
        "failed": ["window"],
    }
    assert result["input_tokens"] == 70 and result["output_tokens"] == 7
    assert len(model.histories) == 2
    assert [m["role"] for m in model.histories[1]] == ["user", "assistant", "user"]
    assert json.loads(model.histories[1][2]["content"])["outcome"] == "projection"
    assert len(stub.calls) == 1


def test_reported_token_cap_stops_before_next_model_call(view, tmp_path, monkeypatch):
    model = FakeModel([answer(action("submit", waypoints=[[1.0, 0.5]]), 20000, 4000)])
    stub = SubmitStub(rejected())
    monkeypatch.setattr(eval_session, "submit", stub)

    _, result = run(tmp_path, view, "agent", "direct", model)

    assert result["status"] == "budget_exhausted"
    assert result["runtime"] is None
    assert result["input_tokens"] == 20000
    assert result["output_tokens"] == 4000
    assert len(model.histories) == 1
    assert len(result["events"]) == 1
    assert result["submissions"] == 1
    assert len(stub.calls) == 1


def test_action_and_submission_caps_are_enforced(view, tmp_path, monkeypatch):
    action_model = FakeModel(
        [answer(action("inspect_window", area="blocked"), 1, 1) for _ in range(4)]
    )
    stub = SubmitStub()
    monkeypatch.setattr(eval_session, "submit", stub)

    _, action_result = run(tmp_path / "actions", view, "agent", "direct", action_model)

    assert action_result["status"] == "budget_exhausted"
    assert len(action_result["events"]) == 4
    assert len(action_model.histories) == 4
    assert action_result["submissions"] == 0
    assert action_result["input_tokens"] == 4 and action_result["output_tokens"] == 4
    assert stub.calls == []
    assert all(event["reply"] == {"blocked": []} for event in action_result["events"])

    submit_model = FakeModel(
        [
            answer(action("submit", waypoints=[[0.5, 0.5]]), 5, 1),
            answer(action("submit", waypoints=[[1.0, 0.5]]), 6, 2),
        ]
    )
    submit_stub = SubmitStub(rejected(), rejected(outcome="invalid"))
    monkeypatch.setattr(eval_session, "submit", submit_stub)

    _, submit_result = run(tmp_path / "submissions", view, "agent", "direct", submit_model)

    assert submit_result["status"] == "budget_exhausted"
    assert submit_result["submissions"] == 2
    assert len(submit_result["events"]) == 2
    assert len(submit_model.histories) == 2
    assert submit_result["input_tokens"] == 11 and submit_result["output_tokens"] == 3
    assert [call["folder"].name for call in submit_stub.calls] == ["01", "02"]


@pytest.mark.parametrize(
    ("arm", "regime"),
    [
        ("naive", "direct"),
        ("naive", "mcp"),
        ("solver", "direct"),
        ("solver", "mcp"),
    ],
)
def test_control_arms_do_not_call_model(arm, regime, view, tmp_path, monkeypatch):
    model = FakeModel([])
    stub = SubmitStub(passed())
    monkeypatch.setattr(eval_session, "submit", stub)

    _, result = run(tmp_path, view, arm, regime, model)

    assert model.histories == []
    assert result["status"] == "passed"
    assert result["runtime"] is None
    assert result["submissions"] == 1
    assert result["input_tokens"] == 0 and result["output_tokens"] == 0
    if regime == "direct":
        assert [event["tool"] for event in result["events"]] == ["submit"]
    else:
        assert [event["tool"] for event in result["events"]] == [
            "inspect_window",
            "submit",
        ]
        inspect_event = result["events"][0]
        assert inspect_event["args"] == {"area": "both"}
        assert inspect_event["reply"] == inspect(view, "both")
        assert inspect_event["input_tokens"] == 0
        assert inspect_event["output_tokens"] == 0
    expected = [[2.0, 0.0]] if arm == "naive" else solve(view)
    assert stub.calls[0]["waypoints"] == expected
    assert stub.calls[0]["folder"].name == "01"
