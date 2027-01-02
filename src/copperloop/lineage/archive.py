"""Use graph evidence to order manual review. Keep independent origins unassigned."""

from ..blind.workorder import canonical, digest, parse
from ..transferlab.contract import need
from . import development, protocol

POLICY = "f214473c6ba425dcee9566254f6a1f8d449ce175187587284f5633829bd80653"
RESULTS = "373ec4103350cddc24c75f280f29dce3e521993efe9213b1f20af2319c881227"


def check(folder, a, b):
    need(protocol.lock(folder) == POLICY == a["policy"] == b["policy"], "wrong_protocol")
    need(canonical(a) == canonical(b) and set(a) == {"policy", "result"}, "lineage_disputed")
    report = development.audit(a["result"])
    totals = report["totals"]
    alerts = totals["known_derivative"]
    need(
        report["automatic_merge"] is False
        and report["pairs"] == 42
        and report["invariance_checks"] == 84,
        "lineage_scope",
    )
    return dict(
        report,
        identical=True,
        known_flagged=alerts.get("possible_lineage", 0) + alerts.get("review", 0),
        synthetic_high=totals["independent_synthetic"].get("possible_lineage", 0),
        shared_template_high=totals["stress_two_hop"].get("possible_lineage", 0),
        unknown=len(report["review_queue"]),
        holdouts_validated=0,
    )


def load(folder):
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurement.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_lock",
    )
    report = check(folder, parse(raw["measurement.json"]), parse(raw["repeat.json"]))
    need(canonical(report) == raw["summary.json"], "lineage_summary")
    return report
