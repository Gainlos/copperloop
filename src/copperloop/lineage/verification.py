"""Recheck both modes, both fixture families and all complementary controls."""

from ..blind.workorder import canonical, digest, parse
from ..intake.cohort import sha
from ..transferlab.contract import need
from . import boundary

POLICY = "69e6513e1b7a6d5a6d2c150fbb9cf98835dba2805a9c42717245107665cda473"
RESULTS = "4ce210a39660e5351bc36d5821d7861167261d0bae8b26e620bba0fdefc75c38"


def check(folder, a, b):
    need(boundary.lock(folder) == POLICY, "isolation_lock")
    for d in (a, b):
        need(d["image"].startswith("sha256:") and sha(d["image"][7:]), "image_digest")
    need(canonical(a) == canonical(b), "disputed_isolation")
    return dict(boundary.summarize(folder, a), identical=True, passes=2)


def load(folder):
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    spec = (folder / "results.lock").read_bytes()
    need(
        digest(spec) == RESULTS and spec == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_lock",
    )
    report = check(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(report) == raw["summary.json"], "isolation_drift")
    return report
