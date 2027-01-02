"""Verify the proposal path and bind it to separately re-read physical evidence."""

from collections import Counter
from copy import deepcopy

from ..blind.workorder import canonical, digest, parse
from ..fieldwork import verification as prior
from ..intake.cohort import sha
from ..lineage import gateway
from ..transferlab import originals, replay
from ..transferlab.contract import JOBS, need, validate
from . import precheck, study

POLICY = "ce6b5ccec4ade3be18cb202f5cb5a81fd85b51a7d777f51aee2e0181791f5ebc"
VALUES = ("series_k", "shunt_k")


def pinned(folder):
    need(study.lock(folder) == POLICY, "policy")
    return POLICY


def same(a, b, reason):
    need(canonical(a) == canonical(b), reason)


def allowed(folder, prior_data):
    """Narrow exceptions only on known failed saved boards, never on a new proposal."""
    permitted = replay.catalog(folder.parent / "v47")
    name = "PWR10-cc/masked"
    second = parse((folder.parent / "v51/repeat.json").read_bytes())
    a, b = [v["grades"][name]["native"]["physical"]["after"] for v in (prior_data, second)]
    need(a["saved"] == b["saved"] and a["diagnostics"] != b["diagnostics"], "historical_record")
    permitted[name] = (a["saved"], {a["diagnostics"], b["diagnostics"]})
    return permitted


def diagnose(saved, value, options):
    need(sha(value) and sha(saved), "physical_digest")
    if options and saved == options[0] and value in options[1]:
        return min(options[1])
    return value


def audit_scan(job, scan, grade, exception):
    if scan["status"] != "observed":
        need(scan["status"] == "unresolved" and scan["issue"], "missing_scan")
        return
    need(
        set(scan) == {"status", "public", "issues", "evidence", "original", "saved", "receipt"},
        "scan_keys",
    )
    issues = scan["issues"]
    need(
        issues == sorted(issues, key=canonical)
        and all(0 <= i < len(JOBS[job]) for v in issues for i in v["affected"]),
        "channel_ownership",
    )
    same(scan["public"], precheck.public(grade["submitted"], issues), "reported_observation")
    if "physical" not in grade:
        need(grade["status"] == "unresolved", "missing_native")
        return
    same(scan["receipt"], grade["receipt"], "receipt")
    before, after = [grade["physical"][k] for k in ("before", "after")]
    need(scan["saved"] == after["saved"] and scan["original"] == before["saved"], "scan_board")
    errors = sum(after["violations"][group]["error"] for group in ("drc", "opens", "parity"))
    need(
        len(issues) == errors
        and not (Counter(x["rule"] for x in issues) - Counter(after["types"])),
        "error_inventory",
    )
    if exception:
        need(grade["status"] == "physical_failure", "failed_control")
    return diagnose(scan["saved"], scan["evidence"], exception) == diagnose(
        after["saved"], after["diagnostics"], exception
    )


def query(name, args, value):
    return dict(
        name=name, args=args, response=digest(canonical(value)), size=len(gateway.wire(value))
    )


def conversation(mode, old, scan, fault, entry, reference):
    """The full planning branch has the same public inputs as the recorded full run.

    Use that trace only after the guest has exited to check every page and charge.
    """
    result = entry["submission"]
    trace = entry["trace"]
    calls = entry["queries"]
    n = len(calls)
    expected = dict(
        empty=True,
        modules=sorted(study.bundle()),
        uid=65532,
        package=False,
        project=False,
        readable=[],
    )
    same(entry["environment"], expected, "boundary")
    sizes = trace["sent"] + trace["received"]
    need(
        trace["phase"] == "done"
        and trace["exit"] == 0
        and trace["closed"] is True
        and 2
        <= n
        == entry["service_calls"]
        == result["queries"]
        == trace["attempts"]
        == trace["returned"]
        <= 32
        and len(trace["sent"]) == n + 3
        and len(trace["received"]) == n + 5
        and all(type(v) is int and 0 < v <= gateway.CAP for v in sizes)
        and entry["packets"] == [trace["sent"][1], 0, *trace["sent"][2:]]
        and trace["received"][-1] == len(gateway.wire(dict(submission=result))),
        "call_accounting",
    )
    bound = scan["receipt"]["submitted"]
    draft = dict(mode=mode, channels=old, snapshot=bound)
    report = study.observation_for(scan["public"], fault)
    prefix = [query("draft", {}, draft), query("preflight", dict(snapshot=bound), report)]
    same(calls[:2], prefix, "preflight_trace")
    full = reference["submission"]
    steps = pairs = 0
    channels = None
    if fault:
        reason = "snapshot_mismatch" if fault == "stale" else fault
    elif mode == "report":
        reason, channels = "report_only", old
    elif mode == "revise" and report["other"]:
        reason = (
            "unlocalized"
            if "fail" in report["checks"].values() and not report["affected"]
            else "other_diagnostics"
        )
    elif mode == "revise" and not report["affected"]:
        need(set(report["checks"].values()) == {"pass"}, "unreported_fault")
        reason, channels = "no_observed_fault", old
    else:
        prefix += reference["queries"]
        steps, pairs = full["steps"], full["pairs"]
        if mode == "restart":
            channels = full["channels"]
            reason = "unchanged_plan" if channels == old else "replanned"
        else:
            channels = deepcopy(old)
            for i in report["affected"]:
                for k, v in full["channels"][i].items():
                    if k not in VALUES:
                        channels[i][k] = v
            reason = "unchanged_geometry" if channels == old else "affected_geometry"
            if channels != old and len(old) == 2 and len(report["affected"]) == 1:
                from .participant import _occupied

                if _occupied(channels[0]).intersects(_occupied(channels[1])):
                    reason, channels = "merged_conflict", None
    same(calls, prefix, "planning_queries")
    status = "declined" if channels is None else ("retained" if channels == old else "revised")
    same(
        result,
        dict(queries=n, steps=steps, pairs=pairs, status=status, reason=reason, channels=channels),
        "policy_action",
    )
    return dict(
        queries=n,
        steps=steps,
        peak_frame=max(sizes),
        wire_bytes=sum(sizes),
        action=status,
        reason=reason,
    )


def changes(job, old, proposal, affected):
    def count(values):
        return [
            i
            for i, (a, b) in enumerate(zip(old, proposal, strict=True))
            if any(a[k] != b[k] for k in a if (k in VALUES) == values)
        ]

    size = validate(job, proposal)
    moved = count(False)
    return dict(
        moved=moved,
        values=count(True),
        outside=sorted(set(moved) - set(affected)),
        lead_mm=size["lead_mm"],
        vias=size["vias"],
    )


def inspect(folder, data):
    need(set(data) == {"inputs", "scans", "decisions", "links", "grades"}, "study_keys")
    refs = originals.references(folder.parent)
    old = study.drafts(folder)
    v51 = parse((folder.parent / "v51/measurements.json").read_bytes())
    v47 = parse((folder.parent / "v47/measurements.json").read_bytes())
    exceptions = allowed(folder, v51)
    roster = study.roster()
    given = data["inputs"]
    same(
        given,
        dict(v51["inputs"], policy=pinned(folder), cases=list(roster), guest=given["guest"]),
        "settings",
    )
    need(
        given["guest"].startswith("sha256:")
        and sha(given["guest"][7:])
        and given["guest"] != given["image"],
        "guest",
    )
    need(data["scans"].keys() == old.keys() and data["decisions"].keys() == roster.keys(), "roster")
    unique = {}
    mapping = {}
    aliases = {}

    def bind(name, job, channels):
        identity = data["links"][name]
        record = data["grades"][identity]
        need(identity == record["submitted"] and sha(identity), "linked_submission")
        plan = canonical([job, channels])
        need(
            mapping.setdefault(plan, identity) == identity
            and aliases.setdefault(identity, plan) == plan,
            "dedup",
        )
        if identity not in unique:
            entry = dict(submission=dict(channels=channels), keepout=None)
            prior.verify_native(
                job,
                entry,
                dict(native=record, status=record["status"]),
                refs,
                given["sources"][job.split("-")[0]],
            )
            unique[identity] = record
        return record

    scans = data["scans"]
    linked = set(old)
    consistent = {}
    baseline = {}
    for key, channels in old.items():
        job, kind = key.split("/")
        record = bind(key, job, channels)
        historical = v51["grades"][key]["native"] if kind == "masked" else v47["cases"][key]
        need(historical["submitted"] == record["submitted"], "draft_identity")
        baseline[key] = record["status"]
        consistent[key] = audit_scan(job, scans[key], record, exceptions.get(key))
    rows = {}
    for name, (key, mode, fault) in roster.items():
        job = key.split("/")[0]
        entry = data["decisions"][name]
        scan = scans[key]
        if "issue" in entry:
            need(
                entry.get("trace", {}).get("closed") is True
                or (entry["issue"] == "preflight_unavailable" and scan["status"] == "unresolved"),
                "guest_cleanup",
            )
            trace = entry.get("trace", {})
            rows[name] = dict(
                status="runtime_error",
                reason=entry["issue"],
                queries=trace.get("attempts", 0),
                action="unavailable",
                submitted=False,
            )
            continue
        stats = conversation(mode, old[key], scan, fault, entry, v51["decisions"][job + "/full"])
        channels = entry["submission"]["channels"]
        status = "declined"
        if channels:
            linked.add(name)
            grade = bind(name, job, channels)
            stats.update(changes(job, old[key], channels, scan["public"]["affected"]))
            status = grade["status"]
        rows[name] = dict(stats, status=status, submitted=channels is not None)
    need(
        linked == data["links"].keys() and unique.keys() == data["grades"].keys(),
        "unassigned_grade",
    )
    return rows, baseline, consistent, exceptions
