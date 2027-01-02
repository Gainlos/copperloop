"""Harbor 0.32.0 runner, with no CopperLoop imports in the participant process."""

from hashlib import sha256
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities

PROGRAM = Path(__file__).with_name("receiver.py")


class Nominal(BaseAgent):
    capabilities = AgentCapabilities()
    policy = "nominal"

    @classmethod
    def name(cls):
        return "cl-" + cls.policy

    @classmethod
    def version(cls):
        return sha256(PROGRAM.read_bytes()).hexdigest()

    async def setup(self, environment):
        await environment.upload_file(PROGRAM, "/tmp/receiver.py")

    async def run(self, instruction, environment, context):
        result = await environment.exec(
            f"python -I /tmp/receiver.py {self.policy}",
            cwd="/work",
            timeout_sec=295,
        )
        if result.return_code:
            (self.logs_dir / "participant-error.txt").write_text(result.stderr or "")
            raise RuntimeError("Receiver participant failed")
        (self.logs_dir / "selection.json").write_text(result.stdout, encoding="utf8")


class Center(Nominal):
    policy = "center"


class Envelope(Nominal):
    policy = "envelope"
