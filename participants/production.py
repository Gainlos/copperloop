"""Harbor participant driver for the two offline assembly strategies."""

from hashlib import sha256
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities

SOURCES = [Path(__file__).with_name(name) for name in ("receiver.py", "supply.py")]


class Greedy(BaseAgent):
    capabilities = AgentCapabilities()
    policy = "greedy"

    @classmethod
    def name(cls):
        return "cl-supply-" + cls.policy

    @classmethod
    def version(cls):
        return sha256(b"".join(sha256(p.read_bytes()).digest() for p in SOURCES)).hexdigest()

    async def setup(self, environment):
        for source in SOURCES:
            await environment.upload_file(source, "/tmp/" + source.name)

    async def run(self, instruction, environment, context):
        result = await environment.exec(
            f"python -I /tmp/supply.py {self.policy}", cwd="/work", timeout_sec=295
        )
        if result.return_code:
            (self.logs_dir / "error.txt").write_text(result.stderr or "")
            raise RuntimeError("Production order failed")
        (self.logs_dir / "selection.json").write_text(result.stdout, encoding="utf8")


class Global(Greedy):
    policy = "global"
