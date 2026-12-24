"""Exercise the model adapter against a local chat-completions stub, without inference."""

import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from copperloop.agent import execute
from copperloop.board import Pour


def test_chat_protocol_through_approval(bare, monkeypatch):
    requests = []
    plan = Pour(layer="B.Cu", inset_mm=1.5)
    calls = [("inspect_pcb", {}), ("preview_zone", plan.model_dump()), ("apply_zone", {})]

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
            data = json.dumps(
                {
                    "id": f"chatcmpl-{i}",
                    "object": "chat.completion",
                    "model": "test-double",
                    "created": 1,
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
        monkeypatch.setenv("OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
        monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            result = asyncio.run(
                execute(
                    bare.parent,
                    "Back layer, 1.5 mm inset, 0.3 mm clearance.",
                    plan,
                    "ollama:test-double",
                    lambda p: p == plan,
                )
            )
        finally:
            server.shutdown()
            worker.join()
    assert result
    assert len(requests) == 4
    assert {t["function"]["name"] for t in requests[0]["tools"]} == {n for n, _ in calls}
    assert requests[-1]["messages"][-1]["role"] == "tool"
    assert requests[-1]["messages"][-1]["tool_call_id"] == "call_2"
    assert '(layer "B.Cu")' in (bare.parent / "after.kicad_pcb").read_text()
