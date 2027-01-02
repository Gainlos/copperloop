"""Redacted A/B diagnostic. Only the verifier's configuration paths vary."""

import argparse
import io
import json
import subprocess
import tarfile
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from ci import pcba_dock as dock
from ci import pcba_public as source
from ci import pcba_public_controls as public
from copperloop.docking import archive, contract
from copperloop.revision import core

ROOT = dock.ROOT / "docs/evaluation"
FOLDER = ROOT / "v73"
CONFIG = {
    "default": {},
    "scratch": {
        "HOME": "/tmp",
        "XDG_CONFIG_HOME": "/tmp/config",
        "XDG_CACHE_HOME": "/tmp/cache",
        "XDG_DATA_HOME": "/tmp/data",
    },
}
ORDER = (
    "default-noop",
    "scratch-noop",
    "scratch-reference",
    "default-reference",
    "default-independent",
    "scratch-independent",
)


def settings(mode):
    return [part for k, v in CONFIG[mode].items() for part in ("-e", k + "=" + v)]


def protocol():
    policy, _ = archive.load(ROOT / "v72")
    return dict(
        task=dock.TASK,
        base=archive.POLICY,
        prior=archive.RESULT,
        strict=policy["receipt"]["binding_sha256"],
        image=dock.IMAGE,
        settings=CONFIG,
        order=list(ORDER),
        examiner=source.digest(public.VERIFY.encode()),
        source=source.digest(Path(__file__).read_bytes()),
        plan=source.digest((FOLDER / "PLAN.md").read_bytes()),
        hints=list(public.ERRORS),
    )


def bounded(docker, pilot, mode, data):
    name = "dock-paths-" + uuid.uuid4().hex
    try:
        return docker.invoke(
            "run",
            "-i",
            "--name",
            name,
            *public.run_flags("tests", pilot),
            *settings(mode),
            dock.IMAGE,
            "-c",
            public.VERIFY,
            "control",
            pilot["artifacts"][0],
            data=data,
            timeout=pilot["verifier_seconds"],
        )
    except (KeyboardInterrupt, subprocess.TimeoutExpired):
        try:
            docker.invoke("rm", "-f", name, timeout=20)
        except (RuntimeError, subprocess.SubprocessError):
            pass
        raise


def triplet(docker, pilot, row, delivery):
    source.require(pilot["artifacts"] == ["/app/output"], "wrong task target")
    with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
        ref = public.bundle(public.stage(z, dock.TASK, "solution"))
        tests = public.stage(z, dock.TASK, "tests")
    blobs = {"noop": public.bundle(tests), "independent": public.bundle({**tests, **delivery})}
    outcome = None
    try:
        prepared = docker.run(dock.IMAGE, pilot, "solution", ref)
        items = public.submission(prepared, pilot["artifacts"][0])
        blobs["reference"] = public.bundle({**tests, **items})
    except subprocess.TimeoutExpired:
        outcome = "timeout"
    except (RuntimeError, ValueError, tarfile.TarError, OSError, subprocess.SubprocessError):
        outcome = "unscored"
    return blobs, outcome


def task(docker, pilot, mode, arm, inputs, failure):
    if arm not in inputs:
        return dict(reward=None, phase="prepare", status=failure, elapsed_ms=0)
    start = time.monotonic()
    phase = "verifier"
    try:
        raw = bounded(docker, pilot, mode, inputs[arm])
        phase = "reward"
        item = contract.reward(raw, public.ERRORS)
        source.require(item["reward"] == public.parse_reward(raw.splitlines()[-1]), "bad pair")
        item["status"] = "scored"
    except subprocess.TimeoutExpired:
        item = dict(status="timeout", reward=None, phase=phase)
    except (ValueError, RuntimeError, subprocess.SubprocessError, OSError):
        item = dict(status="unscored", reward=None, phase=phase)
    return dict(elapsed_ms=round((time.monotonic() - start) * 1000), **item)


def run(project, out):
    from copperloop.dockdiag.evidence import POLICY

    record = protocol()
    source.require(
        contract.pin(record) == POLICY
        and contract.pin(core._read_record(FOLDER / "protocol.json")) == POLICY,
        "path protocol",
    )
    policy, prior = archive.load(ROOT / "v72")
    source.require(archive.project(project, policy) == prior["readback"], "readback drift")
    saved = {f["name"]: (project / f["name"]).read_bytes() for f in policy["receipt"]["files"]}
    packed, _ = dock.candidate._canonical(saved)
    proposal = dock.files(packed, record["strict"])
    row, build, vis, brief = dock.context()
    pilot = row["contract"]
    source.require(
        contract.pin(dock.spec(ROOT / "v72", policy["receipt"], policy["checks"]))
        == archive.POLICY,
        "prior changed",
    )
    core._fresh(out, (ROOT, project, source.CACHE, dock.SRC))
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        dock.load(docker, pilot, build)
        tools = docker.run(dock.IMAGE, pilot, "probe").decode().splitlines()
        source.require(tools == archive.TOOLS, "probe")
        out.mkdir(parents=True)
        core._write_record(out / "start.json", dict(policy=POLICY, tools=tools))
        inputs, fail = triplet(docker, pilot, row, proposal)
        runs = []
        for key in ORDER:
            mode, arm = key.split("-")
            entry = dict(key=key, **task(docker, pilot, mode, arm, inputs, fail))
            core._write_record(out / (key + ".json"), entry)
            runs.append(entry)
            print(json.dumps(entry), flush=True)
        core._write_record(out / "runs.json", dict(policy=POLICY, tools=tools, runs=runs))
    return 0 if all(x["status"] == "scored" for x in runs) else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    a = parser.parse_args()
    raise SystemExit(run(a.project, a.out))
