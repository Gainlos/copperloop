"""Report analytical reachability separately from the stratified native checks."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..extension import audit, electrical, package, schema
from ..filterbench import audit as prior
from ..intake.cohort import sha
from ..studio.tools import need
from . import experiment, grid

RESULTS = "bd73de312e87c17b70511891b87046bd33c6f2a59294afa6c68b21f61a81a14d"
PLAN = "3256454fe6a77b74bcdca58255105e4e51c93e776320f816b3bdffe42e4a4060"
POLICY = "268b50139c83c307dc1b550c4ac20a45f9764877da29c79dc427991fdc8f4af8"
ARCHIVE = (
    "protocol.json",
    "gates.json",
    "assignments.json",
    "measurements.json",
    "repeat.json",
    "summary.json",
)


def inspect(folder, record, data):
    need(
        set(data) == {"image", "assignment", "cases"}
        and data["assignment"] == digest(canonical(record))
        and record["policy"] == POLICY
        and data["image"].startswith("sha256:")
        and sha(data["image"][7:]),
        "measurement_scope",
    )
    need(data["cases"].keys() == record["submissions"].keys(), "native_roster")
    row, original, material = prior.reference(folder.parent / "v41")
    source = digest(canonical(material))
    need(source == record["source"], "source_binding")
    reference = None
    observed = {}
    for key, case in data["cases"].items():
        design = grid.draft(key)
        submitted = case["submitted"]
        expected = dict(
            plan=digest(canonical(design)),
            source=source,
            bom=digest(package.bom(design["parts"])),
            submitted=submitted,
            schema=package.FORMAT,
            size=schema.validate(**design),
        )
        need(
            sha(submitted) and canonical(expected) == canonical(record["submissions"][key]),
            "assignment_binding",
        )
        state = case["status"]
        if "issue" in case:
            need(
                state == "unresolved"
                and set(case) == {"submitted", "status", "issue"}
                and case["issue"],
                "worker_error",
            )
            observed[key] = dict(status=state, issue=case["issue"])
            continue
        need(canonical(case["receipt"]) == canonical(expected), "submitted_binding")
        pcb = case["physical"]
        identity = (pcb["before"], pcb["libraries"])
        reference = reference or identity
        need(identity == reference, "inconsistent_reference")
        good = audit.physical(row, original, design, pcb)
        fields = {"submitted", "receipt", "physical", "status"}
        if not good:
            need(state == "physical_failure" and set(case) == fields, "physical_failure")
            observed[key] = dict(status=state, types=pcb["after"]["types"])
            continue
        need(set(case) == fields | {"electrical"}, "missing_simulation")
        report = electrical.audit(pcb["parts"], case["electrical"])
        need(report["status"] == state, "electrical_decision")
        observed[key] = dict(status=state, failed=report["failed"], missing=report["unresolved"])
    return observed


def matched(initial, final):
    if "unresolved" in (initial, final):
        return "unresolved"
    if initial == "pass":
        return "preserved" if final == "pass" else "damage"
    return "repair" if final == "pass" else "still_failing"


def transitions(selected, observed):
    counts = {}
    for arm in grid.ARMS:
        results = Counter()
        tests = 1 if arm.startswith("nominal") else 0 if arm in ("keep", "forced") else 9
        for start, actions in selected.items():
            target = actions[arm]
            before = observed[start]["status"]
            after = observed[target]["status"]
            results[matched(before, after)] += 1
            results["passed"] += int(after == "pass")
            results["edits"] += int(start != target)
            results["tests"] += tests
        counts[arm] = {
            k: results[k]
            for k in (
                "tests",
                "edits",
                "repair",
                "damage",
                "preserved",
                "still_failing",
                "unresolved",
                "passed",
            )
        }
    return counts


def compare(folder, plan, a, b):
    record = experiment.load_plan(folder, plan)
    need(record["policy"] == POLICY, "wrong_policy")
    first, second = inspect(folder, record, a), inspect(folder, record, b)
    observed = {}
    for key, item in first.items():
        agree = (
            a["image"] == b["image"]
            and item == second[key]
            and canonical(a["cases"][key]) == canonical(b["cases"][key])
        )
        observed[key] = item if agree else dict(status="unresolved", issue="record_disagreement")
    grid_data = parse((plan / "gates.json").read_bytes())
    mismatches = {}
    for key, case in observed.items():
        if case["status"] not in ("pass", "electrical_failure"):
            continue
        predicted = grid_data[key] == "0" * 27
        if predicted != (case["status"] == "pass"):
            mismatches[key] = dict(self_test=predicted, native=case["status"])
    allocations = record["allocation"]
    selected = allocations["selected"]
    counts = transitions(selected, observed)
    paired = {}
    for arm in grid.ARMS:
        entries = Counter()
        for choices in selected.values():
            ref = observed[choices[arm]]["status"]
            full = observed[choices["full"]]["status"]
            entries[matched(ref, full)] += 1
        paired[arm] = dict(
            full_only=entries["repair"],
            comparison_only=entries["damage"],
            both=entries["preserved"],
            neither=entries["still_failing"],
            unresolved=entries["unresolved"],
        )
    return dict(
        analytical=allocations["grid"],
        strata=allocations["groups"],
        native=dict(
            decisions=counts,
            against_full=paired,
            by_family={
                k: transitions({s: r for s, r in selected.items() if grid.family(s) == k}, observed)
                for k in ("single", "divider")
            },
            observations=observed,
            mismatches=mismatches,
        ),
        totals=dict(
            development_projects=1,
            topologies=2,
            model_calls=0,
            population=len(grid_data),
            policies=len(grid.ARMS),
            audit_starts=len(selected),
            audit_assignments=len(selected) * len(grid.ARMS),
            distinct_filesets=len(observed),
            identical=canonical(a) == canonical(b),
            matches_fixed_plan=digest(canonical(record)) == PLAN,
            missing_metrics=sum(bool(r.get("missing")) for r in observed.values()),
            native_status=dict(Counter(r["status"] for r in observed.values())),
            electrical_disagreements=len(mismatches),
        ),
    )


def load(folder):
    raw = {n: (folder / n).read_bytes() for n in ARCHIVE}
    need(
        (folder / "results.lock").read_bytes() == canonical({k: digest(v) for k, v in raw.items()})
        and digest(raw["assignments.json"]) == PLAN
        and digest((folder / "results.lock").read_bytes()) == RESULTS,
        "contrast_bytes",
    )
    result = compare(folder, folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(result) == raw["summary.json"], "contrast_summary")
    return result
