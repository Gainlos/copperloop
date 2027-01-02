"""Exercise a separate stdio server process, without a provider or the source tree in a prompt."""

import asyncio
import json
import shutil
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl

from copperloop.inspection import policy
from copperloop.inspection.audit import _raw
from copperloop.inspection.session import URI, inspect
from copperloop.receivers.spec import BOARDS

ROOT = Path("/usr/share/kicad/demos")
pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli") and ROOT.is_dir()),
    reason="requires original KiCad demo projects in the pinned image",
)


def test_external_mcp_recovery_with_fresh_native_grades(tmp_path):
    target = tmp_path / "external"
    bench = BOARDS["N01"]

    async def run():
        import os

        config = StdioServerParameters(
            command=sys.executable,
            args=[
                "-c",
                "from copperloop.cli import main; raise SystemExit(main())",
                "inspect",
                "serve",
                bench.key,
                "--view",
                "aliased",
                "--out",
                str(target),
            ],
            env={
                k: os.environ[k]
                for k in ("PATH", "PYTHONPATH", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "HOME")
                if k in os.environ
            },
        )
        async with stdio_client(config) as channels, ClientSession(*channels) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "component",
                "connections",
                "submit_changes",
            }
            assert [str(r.uri) for r in (await client.list_resources()).resources] == [URI]
            order = json.loads((await client.read_resource(AnyUrl(URI))).contents[0].text)
            responses = []

            async def call(tool, args):
                result = await client.call_tool(tool, args)
                assert not result.isError
                reply = json.loads(result.content[0].text)
                responses.append(reply)
                return reply

            await policy.run("repair", order, call)
            assert [r["status"] for r in responses if "passed" in r] == [
                "electrical_failure",
                "pass",
            ]
            assert responses[-1]["submissions_left"] == 0
            assert (await call("submit_changes", {"changes": {}}))["error"] == "session_closed"

    asyncio.run(run())
    trial = dict(case=bench.key, view="aliased", policy="external")
    stored = _raw(target, bench, trial, inspect(bench, ROOT, "aliased"))
    assert stored["summary"]["status"] == "passed"
    assert all(r["status"] == "measured" for r in stored["attempts"])
    (target / "try-1/evidence/grade.json").write_text("{}")
    with pytest.raises(KeyError):
        _raw(target, bench, trial, inspect(bench, ROOT, "aliased"))
