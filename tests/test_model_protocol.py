"""Exercise the model adapter against a local chat-completions stub, without inference."""

import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from pydantic_ai.providers.deepseek import DeepSeekProvider

from copperloop.agent import execute
from copperloop.board import Pour
from copperloop.experiment import Task
from copperloop.models import DEFAULT_MODEL, live_model


@pytest.mark.parametrize("deepseek", [True, False])
def test_chat_protocol_through_approval(bare, monkeypatch, fake_kicad, deepseek):
    requests = []
    plan = Pour(layer="B.Cu")
    calls = [
        ("inspect_pcb", {}),
        ("preview_zone", Pour().model_dump()),
        ("apply_zone", {}),
        ("preview_zone", plan.model_dump()),
        ("apply_zone", {}),
    ]

    class Endpoint(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            i = len(requests) - 1
            step = {"role": "assistant", "content": "Done."}
            if i < len(calls):
                name, args = calls[i]
                step = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "type": "function",
                            "id": f"call_{i}",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                }
            if deepseek:
                step["reasoning_content"] = "private-test-field"
            data = json.dumps(
                {
                    "id": f"chatcmpl-{i}",
                    "object": "chat.completion",
                    "model": "test-double",
                    "created": 1,
                    "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
                    "choices": [
                        {
                            "index": 0,
                            "message": step,
                            "finish_reason": "tool_calls" if i < len(calls) else "stop",
                        }
                    ],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", 0), Endpoint) as server:
        endpoint = f"http://127.0.0.1:{server.server_port}/v1"
        monkeypatch.setenv("OLLAMA_BASE_URL", endpoint)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "stub-secret")
        monkeypatch.setattr(DeepSeekProvider, "base_url", property(lambda _: endpoint))
        monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            result = asyncio.run(
                execute(
                    bare.parent,
                    "Try front first. 90% fill.",
                    Task(plans=(Pour(), plan), min_coverage=90),
                    live_model(DEFAULT_MODEL if deepseek else "ollama:test-double", dsh=False),
                    lambda p: True,
                )
            )
        finally:
            server.shutdown()
            worker.join()
    assert result
    assert len(requests) == 6
    assert result["usage"]["input_tokens"] == 600
    assert result["usage"]["output_tokens"] == 60
    if deepseek:
        assert requests[3]["messages"][-2]["reasoning_content"] == "private-test-field"
        trace = (bare.parent / "trace.json").read_text()
        assert "private-test-field" not in trace and "stub-secret" not in trace
    feedback = json.loads(requests[3]["messages"][-1]["content"])
    assert feedback["grade"]["coverage_pct"] == 60
    assert feedback["required_coverage_pct"] == 90
    assert feedback["failed_checks"] == ["minimum_coverage"]
    assert feedback["attempts_remaining"] == 1
    assert result["usage"]["tool_calls"] == 5
    assert result["attempts"][-1]["grade"]["passed"]
    assert {t["function"]["name"] for t in requests[0]["tools"]} == {n for n, _ in calls}
    assert requests[-1]["messages"][-1]["role"] == "tool"
    assert requests[-1]["messages"][-1]["tool_call_id"] == "call_4"
    assert '(layer "B.Cu")' in (bare.parent / "attempts/02/after.kicad_pcb").read_text()
