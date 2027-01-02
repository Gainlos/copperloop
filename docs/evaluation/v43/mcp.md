# CopperLoop Studio MCP adapter

The trusted host binds an existing synchronous session. The adapter starts no server during import. The project uses the MCP SDK's FastMCP server and stdio transport. Keep stdout exclusive to protocol frames. The host supplies the workspace and session, plus any logging on stderr.

```python
from copperloop.studio.mcp import build


def serve(call):
    build(call).run(transport="stdio")
```

The server exposes eight tools. All arguments are JSON objects. Call `brief` first and retain the most recent revision and remaining budget. Each valid request invokes the session exactly once.

| Tool | Arguments | Purpose |
| --- | --- | --- |
| `brief` | empty | Read the task and default test plan |
| `anchors` | empty | Find original signal and return contacts |
| `window` | x, y, radius, optional offset and limit | Read a square source-geometry page in mm. Defaults are 0 and 32 |
| `draft` | empty | Read the current draft |
| `propose` | design object, revision integer | Propose a complete design |
| `edit` | revision integer, values object | Map existing passive references to replacement value strings |
| `self_test` | revision integer, plan object | Run a session test. The plan can be copied from `brief`'s `result.default_plan` |
| `submit` | revision integer | Submit for independent review |

Successful replies contain `ok=true`, integer `revision`, string `state`, integer `remaining` and a JSON object `result`. A session refusal contains `ok=false` and an `error` string in place of `result`. Both shapes preserve the optional `head` digest when the host supplies 64 hexadecimal characters. The client receives the receipt in structured content and as JSON text. All nested output must also be JSON data.

The adapter validates raw arguments before conversion. Extra top-level keys, integer fields supplied as booleans or floats, numeric strings, and string-encoded plans or designs return an MCP protocol error before dispatch. Tool queries do not expose file paths, approval, export or scoring operations. The callback owns domain rules, stale revision checks, budget accounting and storage. A callback exception or invalid response produces only an opaque protocol error. No automatic retry occurs because session state might have changed. Inspect session state before resending a mutating request.

Verification used the SDK's in-memory client with synthetic callbacks for discovery, all eight calls, malformed requests, redacted errors and optional digests. A separate dummy stdio child process verified initialization, discovery, window defaults and recovery after a malformed self-test. These checks never open a workspace or consume a model budget.
