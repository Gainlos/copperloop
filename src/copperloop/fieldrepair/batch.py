"""Isolated decisions and serialized KiCad handoffs on the host."""

import time
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..probework import projects
from ..revision import core
from ..testrepair import participant as agent
from ..testrepair import runner as previous
from ..transferlab.contract import need
from . import service


def bundle(arm):
    need(arm in service.METHODS, "policy")
    source = (
        Path(agent.__file__).read_bytes()
        + f'\n\ndef solve(ask):\n    return act(ask,"{arm}")\n'.encode()
    )
    return gateway.bundle(
        source,
        ordinal=Path(agent.ordinal.__file__).read_bytes(),
        tests=Path(agent.tests.__file__).read_bytes(),
    )


def identity():
    return dict(
        layer=runtime.LAYER,
        schemas=service.SCHEMAS,
        limit=service.BUDGET,
        methods=list(service.METHODS),
        keys=list(service.KEYS),
        timeout=120,
        clients={arm: core._index(bundle(arm)) for arm in service.METHODS},
        code={
            m.__name__: digest(Path(m.__file__).read_bytes())
            for m in (gateway, runtime, service, projects)
        },
    )


def read(case, source, files):
    if case[0] == "lever":
        design = tuple(
            projects.readback.inspect(files, source[0], source[1])["selection"]["design"]
        )
    else:
        design = projects.policy.apply(projects.evidence.examine(files, source[2]))
    result = (*case[:2], design)
    need(files == projects.generate(source, result), "independent readback")
    return result


def cases():
    return {c[1]: c for c in service.cases.benchmark() if c[1] in service.KEYS}


def prepare(folder, root, source, image):
    previous.load(folder.parent / "v101")
    inputs = {}
    need(not root.exists() and not root.is_symlink(), "target")
    root.mkdir(parents=True)
    for k, case in cases().items():
        files = projects.generate(source, case)
        index = core._index(files)
        path = root / pin(index)
        if not path.exists():
            core._write_snapshot(path, files)
        stored = core._read_snapshot(path, index)
        actual = read(case, source, stored)
        need(actual == case, "initial")
        inputs[k] = dict(case=actual, files=index)
    spec = dict(
        program=identity(),
        inputs=inputs,
        prior=previous.LOCK,
        image=runtime.inspect(image),
        plan=digest((folder / "PLAN.md").read_bytes()),
        driver=digest(Path(__file__).read_bytes()),
    )
    core._write_record(root / "protocol.json", spec)
    return spec


async def run(spec, source, root, out, reverse):
    need(
        core._read_record(root / "protocol.json") == spec and spec["program"] == identity(),
        "protocol",
    )
    core._fresh(out, (root,))
    out.mkdir(parents=True)
    loops = [(k, a) for k in service.KEYS for a in service.METHODS]
    for key, method in loops[::-1] if reverse else loops:
        job = spec["inputs"][key]
        index = job["files"]
        files = core._read_snapshot(root / pin(index), index)
        initial = read(job["case"], source, files)
        need(pin(initial) == pin(job["case"]), "input drift")
        task = service.Bench(initial)
        public = gateway.Public(service.SCHEMAS, task.ask)
        t = time.monotonic_ns()
        channel = await gateway.execute(spec["image"], bundle(method), public=public, timeout=120)
        elapsed = (time.monotonic_ns() - t) // 1000000
        decision = task.decision
        label = key + "-" + method
        dest = out / label
        dest.mkdir()
        details = None
        if "issue" not in channel:
            need(decision is not None and pin(channel["submission"]) == pin(decision), "conclusion")
            if "levels" in decision:
                target = (*initial[:2], service.cases.parts(initial[0], decision["levels"]))
                saved = projects.generate(source, target)
                index = core._index(saved)
                core._write_snapshot(dest / "project", saved)
                result = read(initial, source, core._read_snapshot(dest / "project", index))
                need(result == target, "output")
                details = dict(case=result, files=index)
        core._write_record(
            dest / "trial.json",
            dict(
                protocol=pin(spec),
                reverse=reverse,
                ledger=task.ledger,
                transport=channel,
                elapsed_ms=elapsed,
                delivery=details,
            ),
        )
        print(
            label,
            elapsed,
            len(task.observed),
            channel.get("issue", "saved" if details else "review"),
            flush=True,
        )
