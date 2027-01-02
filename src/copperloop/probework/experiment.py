"""Bind generated projects before exposing the instrument to any guest."""

from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..revision import core
from ..stresstest import runner as previous
from ..transferlab.contract import need
from . import projects, transport


def inputs(folder, base, boards, lever, dock, image):
    previous.load(base / "v99")
    initial = projects.sources(base, lever, dock)
    index = core._read_record(boards / "index.json")
    need(index.keys() == set(projects.KEYS), "case identifiers")
    need(
        not boards.is_symlink()
        and {p.name for p in boards.iterdir()}
        == {"index.json", *[pin(v["files"]) for v in index.values()]},
        "input set",
    )
    for n in projects.KEYS:
        files = core._read_snapshot(boards / pin(index[n]["files"]), index[n]["files"])
        spec = projects.read(initial, files, n)
        need(pin(spec) == pin(index[n]["case"]), "project identity")
    return dict(
        inputs=index,
        image=image,
        prior=previous.LOCK,
        program=transport.identity(),
        code={m.__name__: digest(Path(m.__file__).read_bytes()) for m in (projects, transport)},
        order=list(projects.KEYS),
        plan=digest((folder / "PLAN.md").read_bytes()),
    )


async def execute(folder, base, boards, lever, dock, out, reverse=False):
    spec = core._read_record(folder / "protocol.json")
    current = inputs(folder, base, boards, lever, dock, spec["image"])
    need(current == spec, "preflight")
    core._fresh(out, (base, boards, lever, dock))
    need(".." not in out.parts, "destination")
    out.mkdir(parents=True)
    steps = [(k, a) for k in spec["order"] for a in spec["program"]["arms"]]
    for key, arm in reversed(steps) if reverse else steps:
        record = await transport.session(spec["image"], spec["inputs"][key]["case"], arm)
        label = key + "-" + arm
        core._write_record(
            out / (label + ".json"), dict(policy=pin(spec), reverse=reverse, **record)
        )
        print(
            label, len(record["ledger"]), record["transport"].get("issue", "returned"), flush=True
        )
