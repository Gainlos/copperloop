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

from ci import leverlab as hub
from ci import pcba_public as source
from ci import pcba_public_controls as public
from copperloop.blind.workorder import digest
from copperloop.docking.contract import pin, reward
from copperloop.revision import core
from copperloop.transferlab.contract import need
from copperloop.veloboard import runner as design

ROOT = Path(__file__).resolve().parents[1]
ARMS = ["noop", "independent", "reference"]


def gate(folder, projects):
    parent = folder.parent
    doc, items = design.load(parent / "v97")
    row, visible = hub.context()
    candidate = doc["arms"]["guard"]
    expected = candidate["catalog"]["inputs"]
    need(
        core._index(visible) == expected
        and row["contract"]["artifacts"] == ["/app/submission"]
        and row["contract"]["verifier_seconds"] == 5400,
        "environment",
    )
    need(
        doc["images"][0] == hub.IMAGE and len(items) == 60 and len(doc["negative"]["guard"]) == 11,
        "preflight",
    )
    need(len(projects) == len({x.resolve() for x in projects}) == 2, "batches")
    deliveries = [design.verify(parent / "v97", p, negatives=True) for p in projects]
    need(deliveries[0] == deliveries[1] and len(deliveries[0]) == 6, "replication")
    return (
        dict(
            task=hub.f.TASK,
            image=hub.IMAGE,
            revision=source.REVISION,
            arm_orders=[ARMS, ARMS[::-1]],
            data=row["sha256"],
            inputs=pin(expected),
            prior=design.LOCK,
            delivery=pin(candidate["live"]["files"]),
            plan=digest((folder / "PLAN.md").read_bytes()),
            environment=pin(row["contract"]),
            vocabulary=list(public.ERRORS),
            code={
                f.name: digest(f.read_bytes())
                for f in (
                    Path(__file__),
                    Path(hub.__file__),
                    Path(source.__file__),
                    Path(public.__file__),
                    ROOT / "src/copperloop/docking/contract.py",
                    ROOT / "src/copperloop/hubtrial/audit.py",
                    Path(design.__file__),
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
                    public.bundle(public.stage(archive, hub.f.TASK, "solution")),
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
            tests = public.stage(archive, hub.f.TASK, "tests")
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
    from copperloop.velotrial.runner import POLICY

    actual, row, deliveries = gate(folder, projects)
    need(pin(actual) == pin(core._read_record(folder / "protocol.json")) == POLICY, "protocol")
    if not sink.exists():
        core._fresh(sink, (folder.parent, *projects, ROOT / "ci", ROOT / "src"))
    else:
        need(
            (sink / "started").is_dir()
            and not sink.is_symlink()
            and not (sink / "started").is_symlink(),
            "resume",
        )
    need(".." not in sink.parts, "path")
    with tempfile.TemporaryDirectory() as temp:
        docker = public.Docker(Path(temp))
        need(docker.image(hub.IMAGE)["Id"] == hub.IMAGE, "runtime")
        (sink / "started").mkdir(parents=True, exist_ok=True)
        (sink / "trials").mkdir(exist_ok=True)
        need(not (sink / "trials").is_symlink(), "trials")
        for i, order in enumerate(actual["arm_orders"], 1):
            for arm in order:
                stamp = sink / "started" / f"{i}-{arm}.json"
                out = sink / "trials" / stamp.name
                token = dict(policy=POLICY, arm=arm, batch=i)
                if stamp.exists():
                    need(core._read_record(stamp) == token, "stamp")
                    if out.exists():
                        need(core._read_record(out)["arm"] == arm, "arm")
                        continue
                    raise ValueError("interrupted slot requires a failure receipt")
                core._write_record(stamp, token)
                record = attempt(docker, row, deliveries[i - 1], arm)
                core._write_record(out, record)
                print(json.dumps(dict(batch=i, arm=arm, status=record["status"])), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("projects", type=Path, nargs=2)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    execute(a.folder, a.projects, a.out)
