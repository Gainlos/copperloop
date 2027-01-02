"""Perform the six frozen, disconnected upstream runs. Never expose raw logs."""

import argparse
import io
import json
import subprocess
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

from ci import pcba_hub as hub
from ci import pcba_public as source
from ci import pcba_public_controls as public
from copperloop.blind.workorder import digest
from copperloop.docking.contract import pin, reward
from copperloop.hub import runner as previous
from copperloop.hubeco import runner as design
from copperloop.hubtrial import safeguard
from copperloop.revision import core
from copperloop.transferlab.contract import need

ROOT = Path(__file__).resolve().parents[1]
ARMS = ["noop", "independent", "reference"]


def gate(folder, projects):
    parent = folder.parent
    doc = design.load(parent / "v81")
    summary = design.audit(parent / "v81", doc)
    row, visible = hub.context()
    expected = previous.load(parent / "v80")["current"]["batch"]["input"]
    need(expected == {k: digest(v) for k, v in visible.items()}, "input drift")
    files = doc["measured"]["summary"]["files"]
    need(len(projects) == len(set(x.resolve() for x in projects)) == 2, "batches")
    deliveries = [core._read_snapshot(path, files) for path in projects]
    guard = safeguard.inspect(visible["baseline/hub.kicad_pcb"], deliveries[0]["board.kicad_pcb"])
    return (
        dict(
            task=hub.TASK,
            image=hub.IMAGE,
            revision=source.REVISION,
            arm_orders=[ARMS, ARMS[::-1]],
            data=row["sha256"],
            inputs=pin(expected),
            prior=design.LOCK,
            delivery=summary["tracked"],
            plan=digest((folder / "PLAN.md").read_bytes()),
            guard=guard,
            environment=pin(row["contract"]),
            vocabulary=list(public.ERRORS),
            code={
                f.name: digest(f.read_bytes())
                for f in (
                    Path(__file__),
                    Path(safeguard.__file__),
                    Path(hub.__file__),
                    Path(source.__file__),
                    Path(public.__file__),
                    ROOT / "src/copperloop/docking/contract.py",
                )
            },
        ),
        row,
        deliveries,
    )


def attempt(docker, row, submission, arm):
    pilot = row["contract"]
    start = time.monotonic()
    phase = "inputs"
    result = dict(arm=arm, reward=None)
    try:
        need(arm in ARMS, "arm")
        with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as archive:
            if arm == "reference":
                phase = "reference"
                response = docker.run(
                    hub.IMAGE,
                    pilot,
                    "solution",
                    public.bundle(public.stage(archive, hub.TASK, "solution")),
                )
                phase = "handoff"
                delivered = public.submission(response, pilot["artifacts"][0])
            elif arm == "independent":
                phase = "handoff"
                delivered = {f"app/submission/{k}": (v, 0o644) for k, v in submission.items()}
                result["binding"] = pin(core._index(submission))
            else:
                delivered = {}
            phase = "verifier"
            tests = public.stage(archive, hub.TASK, "tests")
            need(not tests.keys() & delivered.keys(), "collision")
            raw = docker.run(hub.IMAGE, pilot, "tests", public.bundle({**tests, **delivered}))
        phase = "reward"
        parsed = reward(raw, public.ERRORS)
        need(parsed["reward"] == public.parse_reward(raw.splitlines()[-1]), "mismatch")
        result.update(status="scored", **parsed)
    except subprocess.TimeoutExpired:
        result.update(status="timeout", phase=phase)
    except (
        ValueError,
        RuntimeError,
        OSError,
        tarfile.TarError,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
    ):
        result.update(status="unscored", phase=phase)
    result["elapsed_ms"] = round(1000 * (time.monotonic() - start))
    return result


def execute(folder, projects, sink):
    from copperloop.hubtrial.runner import POLICY

    actual, row, deliveries = gate(folder, projects)
    need(pin(actual) == pin(core._read_record(folder / "protocol.json")) == POLICY, "protocol")
    core._fresh(sink, (folder.parent, *projects, ROOT / "ci", ROOT / "src"))
    with tempfile.TemporaryDirectory() as temp:
        docker = public.Docker(Path(temp))
        need(docker.image(hub.IMAGE)["Id"] == hub.IMAGE, "runtime")
        sink.mkdir(parents=True)
        for i, order in enumerate(actual["arm_orders"], 1):
            for arm in order:
                record = attempt(docker, row, deliveries[i - 1], arm)
                core._write_record(sink / f"{i}-{arm}.json", record)
                print(json.dumps(dict(batch=i, arm=arm, status=record["status"])), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("projects", type=Path, nargs=2)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    execute(a.folder, a.projects, a.out)
