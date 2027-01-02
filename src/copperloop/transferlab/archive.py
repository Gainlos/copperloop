"""Offline, externally pinned entrypoint to the complete incident and contact histories."""

from ..blind.workorder import canonical, digest, parse
from . import audit, replay
from .contract import need

POLICY = "63f3a73ee18ab278b26f62af14d61ae170bc0d8eeaa32e838fe093b99f406c8d"
RESULTS = "ff2f88c2778800dadb7ea29fee27fbf316a3377c88fe7c27eef378c71aa181d4"


def pinned(folder):
    need(replay.lock(folder) == POLICY, "protocol_binding")
    return POLICY


def load(folder):
    pinned(folder)
    raw = {k: (folder / k).read_bytes() for k in audit.ARCHIVE}
    spec = (folder / "results.lock").read_bytes()
    need(
        digest(spec) == RESULTS and spec == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_lock",
    )
    result = replay.compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(result) == raw["summary.json"], "summary_changed")
    return result


def compare(folder, paths):
    files = [r / "measurements.json" for r in paths]
    need(not files[0].samefile(files[1]), "distinct_replays")
    records = []
    for path in files:
        raw = path.read_bytes()
        proof = (path.parent / "review.json").read_bytes()
        need(
            proof == canonical(dict(policy=pinned(folder), measurement=digest(raw))), "run_binding"
        )
        records.append(parse(raw))
    result = replay.compare(folder, *records)
    return dict(
        result["totals"],
        same_as_archive=[
            f.read_bytes() == (folder / k).read_bytes()
            for f, k in zip(files, ("measurements.json", "repeat.json"), strict=True)
        ],
    )
