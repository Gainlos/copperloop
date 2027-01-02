"""One bounded post-score projection for two frozen development submissions."""

import argparse
import io
import json
import tempfile
import zipfile
from pathlib import Path

from ci import pcba_dock as dock
from ci import pcba_dock_eco as eco
from ci import pcba_dock_paths as paths
from ci import pcba_public as source
from ci import pcba_public_controls as public
from copperloop.disclosure import reduce
from copperloop.dockeco import archive
from copperloop.docking import contract
from copperloop.revision import core

FOLDER = paths.ROOT / "v75"
ORDER = ["noop", "reference", "original", "modified"]
CODE = Path(reduce.__file__).read_bytes()
TAIL = """
try:
    public_states = project((p / "result.json").read_text())
except (ValueError, TypeError, RecursionError, OSError, AttributeError):
    public_states = {key: "unknown" for key in TOPICS}
print(json.dumps(public_states))
"""
VERIFIER = public.VERIFY.removesuffix("CHECK\n") + CODE.decode() + TAIL + "CHECK\n"


def plan():
    config, prior, _ = archive.pinned(eco.FOLDER)
    archive.load(eco.FOLDER)
    source.require(
        contract.pin(eco.protocol(config["build"], config["spice"])) == archive.POLICY, "lock"
    )
    return dict(
        abi=1,
        task=dock.TASK,
        order=ORDER,
        prior=archive.RESULT,
        decisions=[
            prior["receipt"]["binding_sha256"],
            config["build"]["receipt"]["binding_sha256"],
        ],
        config=contract.pin(paths.protocol()),
        vocabulary=source.digest(CODE),
        driver=source.digest(Path(__file__).read_bytes()),
        settings=paths.CONFIG["scratch"],
        plan=source.digest((FOLDER / "PLAN.md").read_bytes()),
        verifier=source.digest(VERIFIER.encode()),
    )


def sanitize(raw):
    source.require(len(raw) <= 4096, "size")
    pair, _, row = raw.rpartition(b"\n") if not raw.endswith(b"\n") else raw[:-1].rpartition(b"\n")
    states = json.loads(row, object_pairs_hook=reduce.unique)
    source.require(type(states) is dict and states.keys() == reduce.TOPICS.keys(), "shape")
    source.require(
        all(type(s) is str and s in ("pass", "fail", "unknown") for s in states.values()), "state"
    )
    return pair, states


class Review:
    def __init__(self, docker):
        self.docker = docker
        self.states = None

    def invoke(self, *args, **opts):
        if args[0] == "rm":
            return self.docker.invoke(*args, **opts)
        source.require(args[0] == "run" and args.count(public.VERIFY) == 1, "command")
        raw = self.docker.invoke(*(VERIFIER if v == public.VERIFY else v for v in args), **opts)
        pair, self.states = sanitize(raw)
        return pair


def execute(original, modified, sink):
    from copperloop.disclosure.audit import POLICY

    source.require(
        contract.pin(plan()) == POLICY == contract.pin(core._read_record(FOLDER / "protocol.json")),
        "plan",
    )
    config, prior, stamp = archive.pinned(eco.FOLDER)
    archive.verify(original, modified, config, prior, stamp)
    _, initial = eco.changed_project(original, prior["receipt"])
    _, final = eco.changed_project(modified, config["build"]["receipt"])
    row, base, _, _ = dock.context()
    pilot = row["contract"]
    core._fresh(sink, (paths.ROOT, source.CACHE, original, modified, dock.SRC))
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        dock.load(docker, pilot, base)
        tools = docker.run(dock.IMAGE, pilot, "probe").decode().splitlines()
        source.require(tools == paths.archive.TOOLS, "runtime")
        header = dict(policy=POLICY, tools=tools)
        sink.mkdir(parents=True)
        core._write_record(sink / "start.json", header)
        inputs, failure = paths.triplet(docker, pilot, row, initial)
        inputs["original"] = inputs.pop("independent")
        with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
            tests = public.stage(z, dock.TASK, "tests")
            source.require(not (tests.keys() & final.keys()), "overlap")
            inputs["modified"] = public.bundle({**tests, **final})
        rows = []
        for key in ORDER:
            observer = Review(docker)
            examiner = observer if key in ORDER[-2:] else docker
            record = paths.task(examiner, pilot, "scratch", key, inputs, failure)
            row = dict(
                key=key, **record, states=observer.states if record["status"] == "scored" else None
            )
            core._write_record(sink / (key + ".json"), row)
            rows.append(row)
            print(json.dumps(row), flush=True)
        core._write_record(sink / "batch.json", dict(**header, runs=rows))
        return 0 if all(r["status"] == "scored" for r in rows) else 2


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("modified", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    raise SystemExit(execute(args.original, args.modified, args.out))
