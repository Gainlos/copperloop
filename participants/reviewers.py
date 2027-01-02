"""Host-side scripted policies with separate write and read-back processes."""

import json
import time
from hashlib import sha256
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities

SOURCES = [Path(__file__).with_name(name) for name in ("receiver.py", "selfcheck.py")]


class Typical(BaseAgent):
    capabilities = AgentCapabilities()
    policy = "typical"

    @classmethod
    def name(cls):
        return "cl-readback-" + cls.policy

    @classmethod
    def version(cls):
        return sha256(
            b"".join(sha256(p.read_bytes()).digest() for p in [*SOURCES, Path(__file__)])
        ).hexdigest()

    async def setup(self, environment):
        for source in SOURCES:
            await environment.upload_file(source, "/tmp/" + source.name)

    async def run(self, instruction, environment, context):
        events = []

        async def invoke(program, option):
            start = time.monotonic_ns()
            result = await environment.exec(
                f"python -I /tmp/{program}.py {option}", cwd="/work", timeout_sec=120
            )
            duration = time.monotonic_ns() - start
            if result.return_code:
                (self.logs_dir / "error.txt").write_text(result.stderr or "")
                raise RuntimeError("Self-check command failed")
            evidence = json.loads(result.stdout)
            events.append(
                dict(program=program, option=option, elapsed_ns=duration, result=evidence)
            )
            (self.logs_dir / "steps.json").write_text(json.dumps(events, allow_nan=False))
            return evidence

        await invoke("receiver", "nominal")
        check = await invoke("selfcheck", "typical" if self.policy == "typical" else "full")
        if self.policy == "respond" and check["failed"]:
            await invoke("receiver", "envelope")
            await invoke("selfcheck", "full")


class Observe(Typical):
    policy = "observe"


class Respond(Typical):
    policy = "respond"
