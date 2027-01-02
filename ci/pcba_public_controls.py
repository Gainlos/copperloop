"""Run public final-stage reference/no-op controls. Uses preloaded, pinned local images."""

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from ci.pcba_public import CACHE, PILOTS, USER, digest, inventory, require, task_bytes

PLATFORM = "linux/amd64"
EXTENSION = (
    "pf-desk-v2.0-upgrade",
    "rf-tab-v0.9-change",
    "sf-spk-v1.0.1-design",
    "vp-aux-v0.1-design",
    "rf-dock-v0.1-design",
    "lw-dim-v1-change-b",
    "ht-ktl-v2.0-upgrade",
)
PROBE = """
set -eu
kicad-cli version
ngspice --version | grep -Eo 'ngspice-[0-9.]+'
if command -v arm-none-eabi-gcc >/dev/null; then arm-none-eabi-gcc -dumpfullversion; else echo absent; fi
/usr/bin/python3 -V
/usr/bin/python3 -IB - <<'LINUX'
import ctypes, os
libc = ctypes.CDLL(None, use_errno=True)
# Only read the Landlock ABI version. The pinned execution platform is Linux x86-64.
abi = libc.syscall(444, 0, 0, 1)
print(abi, ctypes.get_errno(), os.getuid())
LINUX
"""
SOLVE = """
set -eu
tar --no-same-owner -C / -xf -
/bin/bash /solution/solve.sh >/tmp/solve.log 2>&1
tar -C "$1" -cf - .
"""
# A closed vocabulary keeps diagnostics useful without exporting any grading traces.
ERRORS = (
    "build policy could not be installed",
    "failed to map segment",
    "file system is read-only",
    "read-only file system",
    "permission denied",
    "operation not permitted",
    "function not implemented",
    "no such file",
    "no module named",
    "cannot open shared object file",
    "exec format error",
    "segmentation fault",
    "signal 11",
    "timed out",
    "timeout",
    "aborted",
    "failed to converge",
    "ngspice failed",
    "ngspice exited",
    "no parseable native",
    "infrastructure_error",
    "unscored",
    "importerror",
    "modulenotfounderror",
    "runtimeerror",
    "assertionerror",
    "keyerror",
    "valueerror",
    "oserror",
    "traceback",
)
VERIFY = """
set -eu
tar --no-same-owner -C / -xf -
rc=0
/bin/bash /tests/test.sh >/tmp/test.log 2>&1 || rc=$?
/usr/bin/python3 -IB - "$rc" <<'CHECK'
import json, sys
from pathlib import Path
p = Path("/logs/verifier")
logs = [Path("/tmp/test.log"), p/"native.log", p/"instrument.log", p/"result.json"]
text = " ".join(x.read_text(errors="ignore")[-250000:] for x in logs if x.is_file()).lower()
hints = [word for word in _DIAGNOSTIC_WORDS_ if word in text]
if sys.argv[1] != "0" or not (p/"reward.txt").is_file():
    if hints:
        print(hints[0])
    sys.exit(1)
packet = json.loads((p / "result.json").read_text())
if 0 < packet["reward"] < 1 and hints:
    print(json.dumps(hints))
print(json.dumps([float((p / "reward.txt").read_text()), packet["reward"]], allow_nan=False))
CHECK
""".replace("_DIAGNOSTIC_WORDS_", repr(ERRORS))


def bundle(files: dict[str, tuple[bytes, int]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.mode, info.size = mode, len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def stage(archive: zipfile.ZipFile, task: str, role: str) -> dict[str, tuple[bytes, int]]:
    require(role in ("environment", "solution", "tests"), "unknown phase")
    prefix = f"{task}/{role}/"
    files = {}
    for entry in archive.infolist():
        if entry.filename.startswith(prefix):
            name = entry.filename.removeprefix(prefix)
            path = name if role == "environment" else f"{role}/{name}"
            files[path] = (
                archive.read(entry),
                0o755 if entry.external_attr >> 16 & 0o111 else 0o644,
            )
    return files


def submission(data: bytes, target: str = "/app/submission") -> dict[str, tuple[bytes, int]]:
    """Repack files only. Neither producer nor verifier sees a writable shared directory."""
    require(target in ("/app/submission", "/app/output"), "invalid handoff target")
    require(len(data) <= 32 * 1024**2, "oversized submission")
    files, directories = {}, set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        for count, member in enumerate(tar):
            name = member.name.removeprefix("./")
            if member.isdir() and member.name == ".":
                continue
            require(
                count < 512
                and not any(x in ("", ".", "..") for x in name.split("/"))
                and "\\" not in name
                and ":" not in name,
                "unsafe submission path",
            )
            path = f"{target[1:]}/{name}"
            parents = {path[:i] for i, ch in enumerate(path) if ch == "/"}
            require(path not in files and not parents & files.keys(), "colliding submission path")
            directories.update(parents)
            if member.isdir():
                directories.add(path)
                continue
            require(
                member.isfile()
                and not member.issparse()
                and 0 <= member.size <= len(data)
                and path not in directories,
                "unsafe submission member",
            )
            files[path] = (tar.extractfile(member).read(), member.mode & 0o755)
    require(bool(files), "empty reference submission")
    return files


def run_flags(role: str, pilot: dict) -> list[str]:
    require(role in ("probe", "solution", "tests"), "unknown role")
    require(
        pilot["artifacts"] in (["/app/submission"], ["/app/output"]), "unexpected artifact path"
    )
    flags = [
        "--rm",
        "--pull=never",
        "--platform",
        PLATFORM,
        "--network=none",
        "--user",
        USER,
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--log-driver=none",
        "--pids-limit=256",
        "--ulimit",
        "core=0:0",
        "--cpus",
        str(pilot["cpus"]),
        "--memory",
        f"{pilot['memory_mb']}m",
        "--memory-swap",
        f"{pilot['memory_mb']}m",
        "--workdir=/app",
        "--entrypoint=/bin/bash",
    ]
    mounts = {"/tmp": 1024}
    if role != "probe":
        mounts |= {pilot["artifacts"][0]: 64, f"/{role}": 64}
    if role == "tests":
        mounts["/logs/verifier"] = 256
        if "landlock" in pilot["sandbox_markers"]:
            mounts["/home/task"] = 32
    for path, size in mounts.items():
        flags += ["--tmpfs", f"{path}:rw,nosuid,nodev,size={size}m,uid=65532,gid=65532,mode=0755"]
    return flags


def parse_reward(output: bytes) -> float:
    scores = json.loads(output)
    require(
        isinstance(scores, list)
        and len(scores) == 2
        and all(type(s) in (int, float) and 0 <= s <= 1 for s in scores)
        and abs(scores[0] - scores[1]) <= 0.0000005,
        "invalid or inconsistent official scores",
    )
    return float(scores[0])


class Docker:
    def __init__(self, root: Path):
        local = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True
        ).strip()
        require(local.startswith("unix:///"), "requires a local Docker Unix socket")
        self.root = root.resolve()
        self.prefix = ["docker", "--config", str(self.root), "-H", local]
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.root), "DOCKER_BUILDKIT": "0"}

    def invoke(self, *args: str, timeout: int = 30, data: bytes = b"") -> bytes:
        result = subprocess.run(
            [*self.prefix, *args],
            env=self.env,
            cwd=self.root,
            input=data,
            capture_output=True,
            timeout=timeout,
        )
        if result.returncode:
            errors = result.stderr.lower()
            hints = (
                b"permission denied",
                b"invalid argument",
                b"read-only file system",
                b"no such file",
                b"not found",
                b"unsupported",
                b"out of memory",
                b"no space left",
                b"failed to resolve",
                b"network is unreachable",
            )
            reason = next((h.decode() for h in hints if h in errors), "unknown")
            if result.stdout.strip() in {hint.encode() for hint in ERRORS}:
                reason = result.stdout.strip().decode()
            raise RuntimeError(f"docker {args[0]} exited {result.returncode} ({reason})")
        return result.stdout

    def image(self, ref: str) -> dict:
        image = json.loads(self.invoke("image", "inspect", ref))[0]
        require(
            image["Os"] + "/" + image["Architecture"] == PLATFORM
            and not any(image["Config"].get(k) for k in ("Volumes", "OnBuild", "Healthcheck")),
            "unexpected image platform, mounts or hooks",
        )
        return image

    def build(self, pilot: dict, context: bytes) -> str:
        base = pilot["base"]
        require(base in self.image(base)["RepoDigests"], "base image digest mismatch")
        output = self.root / uuid.uuid4().hex
        self.invoke(
            "build",
            "--network=none",
            "--pull=false",
            "--platform",
            PLATFORM,
            "--memory",
            f"{pilot['memory_mb']}m",
            "--memory-swap",
            f"{pilot['memory_mb']}m",
            "--cpu-period=100000",
            f"--cpu-quota={100000 * pilot['cpus']}",
            "--iidfile",
            str(output),
            "-",
            timeout=pilot["build_seconds"],
            data=context,
        )
        ref = output.read_text().strip()
        require(bool(re.fullmatch("sha256:[0-9a-f]{64}", ref)), "bad image id")
        # lw-dim leaves root as its image default. The UID is always overridden at run time.
        require(self.image(ref)["Config"]["User"] in (USER, "root"), "unexpected final user")
        return ref

    def run(self, image: str, pilot: dict, role: str, data: bytes = b"") -> bytes:
        name = "pcba-control-" + uuid.uuid4().hex
        command = {"probe": PROBE, "solution": SOLVE, "tests": VERIFY}[role]
        timeout = {"probe": 60, "solution": 120, "tests": pilot["verifier_seconds"]}[role]
        try:
            return self.invoke(
                "run",
                "-i",
                "--name",
                name,
                *run_flags(role, pilot),
                image,
                "-c",
                command,
                "control",
                pilot["artifacts"][0],
                data=data,
                timeout=timeout,
            )
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            subprocess.run(
                [*self.prefix, "rm", "-f", name],
                capture_output=True,
                env=self.env,
                cwd=self.root,
                timeout=20,
            )
            raise


def controls(docker: Docker, task: str, row: dict) -> dict:
    pilot = row["contract"]
    with zipfile.ZipFile(io.BytesIO(task_bytes(row))) as archive:
        print(f"{task} building", file=sys.stderr, flush=True)
        context = bundle(stage(archive, task, "environment"))
        image = docker.build(pilot, context)
        tools = docker.run(image, pilot, "probe").decode().splitlines()
        require(
            len(tools) == 5
            and re.fullmatch(r"-?\d+ \d+ 65532", tools[4])
            and all(re.fullmatch(r"(ngspice-|Python )?\d+(\.\d+)+|absent", s) for s in tools[:4]),
            "unrecognized tool versions",
        )
        abi, linux_errno, uid = map(int, tools.pop().split())
        record = {
            "runtime_uid": uid,
            "landlock_abi": abi if abi >= 0 else None,
            "landlock_errno": linux_errno if abi == -1 else None,
            "task": task,
            "zip_sha256": row["sha256"],
            "base": pilot["base"],
            "context_sha256": digest(context),
            "image": image,
            "tools": dict(
                zip(("kicad-cli", "ngspice", "arm-none-eabi-gcc", "python"), tools, strict=True)
            ),
            "runs": [],
        }
        for arm, expected in (("noop", 0), ("reference", 1)):
            print(f"{task} {arm}", file=sys.stderr, flush=True)
            started = time.monotonic()
            run = {"arm": arm, "expected": expected, "reward": None, "matched": False}
            phase = "producer"
            try:
                inputs = stage(archive, task, "tests")
                if arm == "reference":
                    files = bundle(stage(archive, task, "solution"))
                    inputs.update(
                        submission(
                            docker.run(image, pilot, "solution", files), pilot["artifacts"][0]
                        )
                    )
                phase = "verifier"
                output = docker.run(image, pilot, "tests", bundle(inputs))
                lines = output.splitlines()
                if len(lines) == 2:
                    hints = json.loads(lines[0])
                    require(
                        isinstance(hints, list) and all(h in ERRORS for h in hints),
                        "bad diagnostic",
                    )
                    run["diagnostic_markers"] = hints
                    output = lines[1]
                reward = parse_reward(output)
                run.update(reward=reward, matched=reward == expected)
            except subprocess.TimeoutExpired:
                run["error"] = "timeout"
            except RuntimeError as exc:
                run["error"] = str(exc)
                if (
                    task == "ht-ktl-v2.0-upgrade"
                    and phase == "verifier"
                    and str(exc).startswith("docker run exited 1 (")
                ):
                    run["diagnostic"] = "verifier_requires_uid_zero"
            except (ValueError, tarfile.TarError):
                run["error"] = "malformed submission or reward"
            if "error" in run:
                run["phase"] = phase
            run["seconds"] = round(time.monotonic() - started, 3)
            record["runs"].append(run)
            print(json.dumps(run), file=sys.stderr, flush=True)
        return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", required=True, help="run trusted pinned controls"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--task", choices=PILOTS + EXTENSION)
    group.add_argument("--extension", action="store_true", help="run the other seven tasks")
    args = parser.parse_args()
    tasks = (args.task,) if args.task else (EXTENSION if args.extension else PILOTS)
    snapshot = inventory()
    rows = {Path(r["file"]).stem: r for r in snapshot.pop("archives")}
    with tempfile.TemporaryDirectory(dir=CACHE) as scratch:
        docker = Docker(Path(scratch))
        report = snapshot | {
            "mode": "docker-final-stage",
            "platform": PLATFORM,
            "runtime_user": USER,
            "docker_engine": docker.invoke("version", "--format", "{{.Server.Version}}")
            .decode()
            .strip(),
            "results": [controls(docker, task, rows[task]) for task in tasks],
        }
    print(json.dumps(report, indent=2))
    return 0 if all(run["matched"] for r in report["results"] for run in r["runs"]) else 1


if __name__ == "__main__":
    sys.exit(main())
