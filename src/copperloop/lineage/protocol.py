"""Pinned development-only screening, deliberately without a split allocator."""

from pathlib import Path

from ..blind.workorder import canonical, digest
from ..extension import trial
from ..filterbench.worker import resolve
from ..pool import runner
from ..revision import core
from ..transferlab import study
from ..transferlab.contract import need
from . import development


def spec(folder):
    return dict(
        schema="development-lineage-1",
        intake=runner.RESULTS,
        pwm=trial.lock(folder.parent / "v42"),
        monitors=study.lock(folder.parent / "v45"),
        modules={
            name: digest(Path(__file__).with_name(name + ".py").read_bytes())
            for name in ("graphs", "development", "protocol")
        },
        plan=digest((folder / "PLAN.md").read_bytes()),
    )


def lock(folder):
    raw = canonical(spec(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "lineage_policy")
    return digest(raw)


def measure(folder, cache, image, out):
    policy = lock(folder)
    core._fresh(out, (folder, cache))
    image = resolve(image)
    data = development.measure(folder.parent, cache, image)
    need(data["image"] == image and lock(folder) == policy, "lineage_drift")
    development.audit(data)
    out.mkdir(parents=True)
    record = dict(policy=policy, result=data)
    core._write_record(out / "measurement.json", record)
    return record
