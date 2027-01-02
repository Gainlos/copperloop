"""Reconstruct file identities and recompute gates, without calling an external engine."""

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..intake.cohort import sha
from ..intake.screen import blockers
from ..lineage import gateway
from ..transferlab.contract import need
from . import controls, inspection, native, participant, replay, study

POLICY = "9b4e4c8a5607962b8cc2a934ece6985cbcb623478ea6448f793cc3afb8d5ef83"
GATES = {
    "clean",
    "diagnostics",
    "protected",
    "legacy",
    "circuit",
    "placement",
    "assembly",
    "routing",
    "decoder",
}


def pinned(folder):
    need(study.lock(folder) == POLICY, "measurement_protocol")
    return POLICY


def same(left, right, reason):
    need(canonical(left) == canonical(right), reason)


def guest(key, entry):
    q = study.question(*key.split("/"))
    need(entry["request"] == digest(canonical(q)) and entry["trace"]["closed"] is True, "input")
    if "issue" in entry:
        need(entry["issue"] and "submission" not in entry, "incomplete_session")
        return
    env = dict(
        empty=True,
        modules=sorted(study.bundle()),
        uid=65532,
        package=False,
        project=False,
        readable=[],
    )
    same(entry["environment"], env, "guest_boundary")
    plan = entry["submission"]
    same(participant.solve_input(q), plan, "selection_drift")

    def size(d):
        return len(gateway.wire(d))

    trace = dict(
        attempts=0,
        returned=0,
        closed=True,
        exit=0,
        phase="done",
        sent=[size(dict(mode="input", input=q))],
        received=[size(dict(environment=env)), size(dict(submission=plan))],
    )
    same(trace, entry["trace"], "unrecorded_call")
    need(entry["packets"] == entry["queries"] == [], "extra_message")
    work = plan["work"]
    need(
        type(work["used"]) is int and 0 <= work["used"] <= work["budget"] == study.BUDGET, "budget"
    )
    if plan["mode"] != "carry":
        need(
            work["used"]
            == sum(work[k] for k in ("midpoint", "corners", "estimates", "placements")),
            "work_total",
        )


def physical(record, files):
    pcb = record["physical"]
    before, after, protected, checks = [
        pcb[k] for k in ("before", "after", "preservation", "checks")
    ]
    for r in (before, after):
        need(
            sha(r["saved"])
            and sha(r["diagnostics"])
            and sum(r["types"].values()) == sum(sum(g.values()) for g in r["violations"].values()),
            "native_identity",
        )
    need(
        blockers(before) == ["size"]
        and before["structure"]["linked"] == 3
        and before["structure"]["nets"] == 3
        and before["types"] == {},
        "base_board",
    )
    need(
        protected["checks"]
        and all(type(v) is bool for v in protected["checks"].values())
        and protected["passed"] is all(protected["checks"].values()),
        "scope",
    )
    need(
        checks["clean"] is (not blockers(after))
        and checks["diagnostics"] is (before["diagnostics"] == after["diagnostics"])
        and checks["protected"] is protected["passed"]
        and all(type(v) is bool for v in checks.values()),
        "native_gates",
    )
    if not all(checks.values()):
        need(
            record["status"] == "physical_failure"
            and "simulation" not in record
            and "measurement" not in record,
            "failed_board",
        )
        return False
    need(
        set(checks) == GATES
        and before["saved"] != after["saved"]
        and not after["types"]
        and after["structure"]["linked"] == 8
        and after["structure"]["nets"] == (4 if pcb["design"][0] == "shunt" else 5),
        "incomplete_board",
    )
    cuts = inspection.thresholds(files[inspection.SETTINGS])
    same(pcb["thresholds"], cuts, "threshold_binding")
    need(native.emit(pcb["design"], pcb["site"], cuts) == files, "saved_plan")
    length = 3.35 + pcb["site"] * 5
    isolated = pcb["design"][0] == "isolated"
    same(
        pcb["geometry"],
        dict(
            segments=7 if isolated else 9,
            lead_mm=round(length, 6),
            track_mm=round(length + (16.025 if isolated else 19.325), 6),
        ),
        "route_metrics",
    )
    return True


def inspect_grade(job, files, record):
    need(job == record["job"] and fingerprint(files) == record["submitted"], "submitted_files")
    if "physical" not in record:
        need(record["status"] == "unresolved" and record["issue"], "missing_native")
        return
    if not physical(record, files):
        return
    profile, version = job.split("/")
    pcb = record["physical"]
    extra = native.load(profile, version, pcb["site"])
    measure = record["measurement"]
    sim = record["simulation"]
    need(
        extra == record["extra_pf"]
        and replay.audit(profile, pcb["design"], extra, measure, record["requests"], sim),
        "corner_replay",
    )
    margins = native.gaps(profile, measure["bounds"], pcb["thresholds"])
    same(record["decoder_margins"], margins, "decoder")
    need(record["status"] == native.decision(measure, sim, margins), "verdict")


def control(label, record):
    if record["status"] != controls.EXPECTED[label]:
        return False
    physical = record["physical"]
    checks = physical["checks"]
    if label in ("pulse", "settling", "identical_weights"):
        required = {"pulse": "glitch", "settling": "settle", "identical_weights": "gap"}[label]
        return record["measurement"]["endpoint"]["failures"] == [required]
    if label == "bad_threshold":
        return min(record["decoder_margins"]) < 0
    if label == "broken":
        return not checks["clean"] and physical["after"]["violations"]["opens"]["error"] > 0
    if label == "missing_order":
        return [k for k, v in checks.items() if not v] == ["assembly"]
    if label == "old_value":
        return not checks["legacy"] and not checks["protected"]
    if label == "unmodified":
        return physical["before"]["saved"] == physical["after"]["saved"] and not checks["readback"]
    return label.endswith(("_near", "_far"))


def inspect(folder, data):
    need(set(data) == {"inputs", "decisions", "assignments", "controls", "grades"}, "record")
    meta = data["inputs"]
    need(
        pinned(folder) == meta["policy"]
        and meta["cases"] == study.roster()
        and all(k.startswith("sha256:") and sha(k[7:]) for k in (meta["guest"], meta["image"]))
        and meta["guest"] != meta["image"]
        and data["decisions"].keys() == set(meta["cases"]),
        "batch",
    )
    for name, entry in data["decisions"].items():
        guest(name, entry)
    jobs, expected, copies = study.inputs_for(data["decisions"])
    same(data["assignments"], jobs, "assembly_selection")
    same(data["controls"], expected, "controls")
    need(data["grades"].keys() == copies.keys(), "missing_grade")
    for k, (job, files) in copies.items():
        inspect_grade(job, files, data["grades"][k])
    return {k: control(k, data["grades"][identity]) for k, identity in expected.items()}
