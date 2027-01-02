"""Keep v45 failures visible. Recheck each v46 result before comparing raw pairs."""

from copy import deepcopy

from ..blind.workorder import canonical, digest, parse
from . import audit, qualification, witness
from .contract import need

POLICY = "1068ac303c39e49ea165edab84dca3bcf5e07caad1b70097bf4ee67b01c3d243"
RESULTS = "673d5de1a32031f0836371c77b6d2c7c91b0ec729e0cd157406fcb7cd27f32a5"


def pinned(folder):
    need(qualification.lock(folder) == POLICY, "wrong_policy")
    return POLICY


def scores(folder, data):
    return audit.inspect(folder, data, lock=qualification.lock, policy=POLICY)


def reconcile(record, choices):
    """Only a known pair in the deliberate open can have a different ordering."""
    row = record["cases"][witness.KEY]
    if "physical" not in row:
        return None
    pcb = row["physical"]
    observed = pcb["after"]
    entry = observed["diagnostics"]
    need(
        row["status"] == "physical_failure"
        and observed["violations"]["opens"]["error"] == 1
        and observed["types"]["unconnected_items"] == 1
        and not pcb["checks"]["native"]
        and not pcb["checks"]["diagnostics"]
        and all(v for k, v in pcb["checks"].items() if k not in ("native", "diagnostics"))
        and entry in choices,
        "unrecognized_open_evidence",
    )
    observed["diagnostics"] = min(choices)
    return dict(digest=entry, ordered_endpoints=choices[entry])


def compare(folder, a, b):
    pinned(folder)
    incident = folder.parent / "v45"
    audit.load(incident)
    old = parse((incident / "measurements.json").read_bytes())
    for trial in (a, b):
        need(
            all(
                canonical(trial[key]) == canonical(old[key])
                for key in ("sources", "participants", "image")
            ),
            "changed_experiment",
        )
    first, second = scores(folder, a), scores(folder, b)
    choices = witness.allowed(folder)
    x, y = deepcopy(a), deepcopy(b)
    evidence = [reconcile(item, choices) for item in (x, y)]
    result = audit.combine(x, y, first, second)
    exact = canonical(a) == canonical(b)
    result["totals"]["equivalent"] = result["totals"]["identical"]
    result["totals"]["identical"] = exact
    result["totals"]["incident_withheld"] = 19
    result["open_evidence"] = evidence
    return result


def load(folder):
    pinned(folder)
    raw = {k: (folder / k).read_bytes() for k in audit.ARCHIVE}
    spec = (folder / "results.lock").read_bytes()
    need(
        digest(spec) == RESULTS and spec == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_lock",
    )
    data = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(data) == raw["summary.json"], "totals_drift")
    return data
