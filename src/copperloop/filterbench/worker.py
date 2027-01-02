"""Run bounded native checks on stages containing only validated project data."""

import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, parse
from ..engineering import review
from ..intake.cohort import sha
from ..revision import core
from ..suite.pack import require
from . import physical


def resolve(image):
    value = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image], text=True
    ).strip()
    require(value.startswith("sha256:") and sha(value[7:]), "unrecognized_image")
    return value


def execute(image, stage, config):
    require(image.startswith("sha256:") and sha(image[7:]), "image_identity")
    src = Path(__file__).resolve().parents[2]
    tag = "filter-" + secrets.token_hex(12)
    args = [
        "docker",
        "run",
        "--pull=never",
        "--rm",
        "--platform",
        "linux/amd64",
        "--name",
        tag,
        "--user",
        "65532:65532",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--cpus",
        "2",
        "--memory",
        "2g",
        "--pids-limit",
        "128",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777",
        "-w",
        "/tmp",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-e",
        "HOME=/tmp",
        "-e",
        "LC_ALL=C",
        "-e",
        "XDG_CACHE_HOME=/tmp/cache",
        "-e",
        "XDG_CONFIG_HOME=/tmp/config",
        "-e",
        "PYTHONPATH=/code",
        "-v",
        f"{src}:/code:ro",
        "-v",
        f"{stage.resolve()}:/input:ro",
        "--entrypoint",
        "python",
        "-i",
        image,
        "-m",
        "copperloop.filterbench.worker",
    ]
    try:
        result = subprocess.run(
            args, input=canonical(config), capture_output=True, timeout=420, check=False
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", tag], timeout=15, check=False, capture_output=True)
        return {"issue": "timeout"}
    if result.returncode:
        return {"issue": "container"}
    return parse(result.stdout)


def staged(image, config, snapshot=None):
    with TemporaryDirectory() as tmp:
        stage = Path(tmp) / "input"
        if snapshot is None:
            stage.mkdir()
        else:
            core._write_snapshot(stage, snapshot)
            config = config | dict(identity=review.fingerprint(snapshot))
        for path in [stage, *stage.rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o444)
        return execute(image, stage, config)


def inspect(config, source, root):
    raw = review.files(source)
    require(review.fingerprint(raw) == config["identity"], "staging_drift")
    paths = config["paths"]
    require(
        set(paths) == {"pcb", "schematic", "project"} and all(v in raw for v in paths.values()),
        "paths",
    )
    core._write_snapshot(root, raw)
    return physical.readback(root, paths, config["value"])


def main():
    config = parse(sys.stdin.buffer.read(16384))
    stage = config["stage"]
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "work"
        try:
            if stage == "cad":
                answer = inspect(config, Path("/input"), root)
            elif stage == "spice":
                from .electrical import verify_spice

                answer = verify_spice(config["uf"], root)
            else:
                raise ValueError("unknown_stage")
        except (
            OSError,
            ValueError,
            RuntimeError,
            TypeError,
            IndexError,
            KeyError,
            ArithmeticError,
        ) as exc:
            answer = dict(issue=stage, kind=type(exc).__name__)
        print(canonical(answer).decode(), end="")


if __name__ == "__main__":
    main()
