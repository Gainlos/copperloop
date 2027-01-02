"""Each run has two fresh read-only inputs, no network and an isolated work tree."""

import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, parse
from ..engineering import review
from ..filterbench.worker import resolve
from ..revision import core


def invoke(image, base, submission, *, job, mode="grade", timeout=300):
    return execute("copperloop.transferlab.native", image, base, submission, job, mode, timeout)


def execute(module, image, base, submission, job, mode, timeout):
    image = resolve(image)
    tag = "portgrade-" + secrets.token_hex(12)
    src = Path(__file__).resolve().parents[2]
    args = [
        "docker",
        "run",
        "--rm",
        "--name",
        tag,
        "--platform",
        "linux/amd64",
        "--pull=never",
        "--network",
        "none",
        "--read-only",
        "--user",
        "65532:65532",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--memory",
        "2g",
        "--pids-limit",
        "128",
        "--cpus",
        "2",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777",
        "-w",
        "/tmp",
        "-e",
        "HOME=/tmp",
        "-e",
        "LC_ALL=C",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-e",
        "PYTHONPATH=/code",
        "-e",
        "XDG_CACHE_HOME=/tmp/cache",
        "-e",
        "XDG_CONFIG_HOME=/tmp/config",
        "-v",
        f"{src}:/code:ro",
    ]
    cfg = dict(
        source=base.source(),
        submitted=review.fingerprint(submission),
        paths=base.paths,
        mode=mode,
        job=job,
    )
    with TemporaryDirectory() as tmp:
        for name, data in (("pristine", base.snapshot), ("delivery", submission)):
            path = Path(tmp) / name
            core._write_snapshot(path, data)
            for item in [path, *path.rglob("*")]:
                item.chmod(0o755 if item.is_dir() else 0o444)
            args.extend(["-v", f"{path.resolve()}:/{name}:ro"])
        args.extend(["--entrypoint", "python", "-i", image, "-m", module])
        try:
            r = subprocess.run(
                args, input=canonical(cfg), capture_output=True, check=False, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            subprocess.run(
                ["docker", "rm", "-f", tag], capture_output=True, check=False, timeout=20
            )
            return dict(status="unresolved", issue="timeout")
    if r.returncode:
        return dict(status="unresolved", issue="worker")
    return parse(r.stdout)
