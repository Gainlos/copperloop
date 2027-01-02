"""Replay the prior isolated decision program and write each actual project."""

import time
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..netboard import recover
from ..netsearch import instrument, participant, trials
from ..netsearch import inventory as inv
from ..revision import core
from ..transferlab.contract import need

PRIOR = "af99b62a0693d9140782fce2de1e939b0ec6b4ba83d98a4f4e63ae092fe1ea24"


def bundle(arm):
    need(arm in inv.ARMS, "arm")
    src = (
        Path(participant.__file__).read_bytes()
        + f'\n\ndef solve(ask):\n    return act(ask,"{arm}")\n'.encode()
    )
    return gateway.bundle(src, tests=Path(participant.tests.__file__).read_bytes())


def jobs():
    return [(idx, arm) for idx in inv.selected()[:8] for arm in inv.ARMS]


def protocol(folder, image):
    previous = folder.parent / "v106"
    need(
        pin(trials.identity(previous))
        == PRIOR
        == pin(core._read_record(previous / "protocol.json")),
        "prior",
    )
    return dict(
        prior=PRIOR,
        plan=digest((folder / "PLAN.md").read_bytes()),
        layer=runtime.LAYER,
        image=image,
        code={
            m.__name__: digest(Path(m.__file__).read_bytes())
            for m in (gateway, runtime, recover, recover.build)
        },
        driver=digest(Path(__file__).read_bytes()),
        clients={a: core._index(bundle(a)) for a in inv.ARMS},
        jobs=pin(jobs()),
        timeout=120,
    )


def deliver(root, assembly, choice):
    design = choice["design"]
    top = choice["topology"]
    files = recover.build.generate(*assembly, design, top)
    core._write_snapshot(root, files)
    observed = recover.inspect(core._read_snapshot(root, core._index(files)), *assembly)
    need([observed["topology"], observed["design"]] == [top, design], "delivery")
    return observed


async def run(spec, assembly, out, reverse):
    need(runtime.inspect(spec["image"]) == spec["image"], "runtime")
    out.mkdir(parents=True)
    for idx, arm in jobs()[::-1] if reverse else jobs():
        bench = instrument.Service(idx)
        public = gateway.Public(instrument.SCHEMAS, bench.ask)
        label = f"{idx}-{arm}"
        work = out / label
        work.mkdir()
        t = time.monotonic_ns()
        channel = await gateway.execute(
            spec["image"], bundle(arm), public=public, timeout=spec["timeout"]
        )
        elapsed = (time.monotonic_ns() - t) // 1000000
        saved = None
        error = None
        if "issue" not in channel:
            need(bench.decision and pin(bench.decision) == pin(channel["submission"]), "answer")
            if "design" in bench.decision:
                try:
                    saved = deliver(work / "project", assembly, bench.decision)
                except (ValueError, RuntimeError, OSError) as exc:
                    error = type(exc).__name__
        row = dict(
            policy=pin(spec),
            reverse=reverse,
            transport=channel,
            elapsed_ms=elapsed,
            ledger=bench.ledger,
            delivery=saved,
            error=error,
        )
        core._write_record(work / "trial.json", row)
        print(
            label,
            elapsed,
            len(bench.ledger),
            channel.get("issue", error or ("saved" if saved else "review")),
            flush=True,
        )
