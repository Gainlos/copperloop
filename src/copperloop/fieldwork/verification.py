"""Recompute call accounting, preserved geometry gates and native decisions."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..intake.cohort import sha
from ..lineage import gateway
from ..transferlab import audit, electrical, exporter, native, originals, spice
from ..transferlab.contract import JOBS, need, validate
from . import queries, region, study

POLICY = "685e6c8d64b709e32581d69e5c432702c9d0caa52c1e356f78d2b77891cef75c"


def pinned(folder):
    need(study.lock(folder) == POLICY, "fieldwork_policy")
    return POLICY


def conversation(job, arm, entry):
    stats = entry["submission"]
    calls = entry["queries"]
    trace = entry["trace"]
    n = len(calls)
    env = dict(
        empty=True,
        modules=sorted(study.bundle()),
        uid=65532,
        package=False,
        project=False,
        readable=[],
    )
    need(canonical(entry["environment"]) == canonical(env), "boundary")
    sizes = trace["sent"] + trace["received"]
    need(
        trace["phase"] == "done"
        and trace["exit"] == 0
        and trace["closed"] is True
        and 0
        < n
        == entry["service_calls"]
        == stats["queries"]
        == trace["attempts"]
        == trace["returned"]
        <= 32
        and len(trace["sent"]) == n + 3
        and len(trace["received"]) == n + 5
        and all(type(k) is int and 0 < k <= gateway.CAP for k in sizes)
        and entry["packets"] == [trace["sent"][1], 0, *trace["sent"][2:]]
        and trace["received"][-1] == len(gateway.wire({"submission": stats})),
        "call_budget",
    )
    names = [c["name"] for c in calls]
    need(
        names[:1] == ["brief"]
        and set(names) == queries.SCHEMAS.keys()
        and Counter(names) == stats["calls"]
        and names.count("brief") == 1
        and names.index("window") > max(i for i, s in enumerate(names) if s == "anchors"),
        "call_order",
    )
    kind = job.split("-")[1]
    brief = dict(
        fixture=kind,
        ports=len(JOBS[job]),
        grid=queries.GRID,
        requirements=queries.FIXTURES[kind],
        units="mm, kOhm, pF, ns",
        profile="v45",
        max_radius=queries.MAX_RADIUS,
        max_calls=queries.MAX_QUERIES,
    )
    need(
        calls[0]["response"] == digest(canonical(brief))
        and calls[0]["size"] == len(gateway.wire(brief)),
        "fixture_binding",
    )
    offsets = {}
    for call in calls:
        name, args = call["name"], call["args"]
        need(
            set(args) == queries.SCHEMAS[name]["properties"].keys()
            and sha(call["response"])
            and type(call["size"]) is int
            and 0 < call["size"] <= gateway.CAP,
            "query_identity",
        )
        if name == "brief":
            continue
        if name == "anchors":
            need(type(args["port"]) is int and 0 <= args["port"] < len(JOBS[job]), "unknown_port")
            tag = (name, args["port"])
        else:
            need(
                all(
                    type(args[k]) in (int, float) and 0 < args[k] <= 250
                    for k in ("x", "y", "radius")
                )
                and args["radius"] <= queries.MAX_RADIUS,
                "window_bounds",
            )
            tag = (name, args["x"], args["y"], args["radius"])
        start = args["offset"]
        need(
            type(start) is int and (start == 0 if tag not in offsets else start > offsets[tag]),
            "page_sequence",
        )
        offsets[tag] = start
    need(all(("anchors", i) in offsets for i in range(len(JOBS[job]))), "missing_port")
    need(
        stats["coverage"] == ("outline_only" if arm == "masked" else "features")
        and stats["pairs"] == 289
        and set(stats["work"]) == {"grid", "bent", "straight", "taps", "joint"}
        and all(type(k) is int and k >= 0 for k in stats["work"].values())
        and 0 <= stats["steps"] == sum(stats["work"].values()) <= 131072,
        "search_budget",
    )
    return dict(
        queries=n,
        steps=stats["steps"],
        peak_frame=max(sizes),
        wire_bytes=sum(sizes),
        submitted=stats["channels"] is not None,
        lead_mm=None,
        vias=None,
    )


def verify_native(job, entry, grade, refs, source):
    proposal = entry["submission"]["channels"]
    size = validate(job, proposal)
    record = grade["native"]
    submitted = record["submitted"]
    need(sha(submitted), "submission_hash")
    if "receipt" not in record:
        need(
            record["status"] in ("unresolved", "invalid_delivery")
            and grade["status"] == record["status"]
            and record.get("issue"),
            "native_exception",
        )
        return record["issue"]
    receipt = dict(
        job=job,
        source=source,
        submitted=submitted,
        size=size,
        plan=digest(canonical(dict(job=job, channels=proposal))),
        bom=digest(exporter.order(job, proposal)),
    )
    need(canonical(receipt) == canonical(record["receipt"]), "receipt_binding")
    row, _, intake = refs[job.split("-")[0]]
    physical = record["physical"]
    clear = audit.readback(job, row, intake, proposal, physical)
    fields = {"submitted", "physical", "status", "receipt"}
    reason = None
    if not clear:
        need(set(record) == fields and record["status"] == "physical_failure", "native_failure")
        reason = ",".join(sorted(k for k, v in physical["checks"].items() if not v))
    else:
        analysis = record["analysis"]
        check = record["spice"]
        need(
            set(record) == fields | {"analysis", "spice"}
            and analysis["kind"] == job.split("-")[1]
            and analysis["channels"] == physical["channels"]
            and electrical.audit(analysis)
            and spice.audit(electrical.spice_cases(analysis), check)
            and native.verdict(analysis, check) == record["status"],
            "electrical_evidence",
        )
        if record["status"] != "pass":
            reason = ",".join(analysis["failed"]) or "incomplete"
    status = record["status"]
    if entry["keepout"] is not None and status == "pass":
        actual = region.inspect(job, proposal, entry["keepout"])
        need(canonical(grade["region"]) == canonical(actual), "region_drift")
        if not actual["clear"]:
            status = "forbidden_region"
            reason = ",".join(actual["contacts"])
    else:
        need("region" not in grade, "unexpected_keepout")
    need(grade["status"] == status, "grade_drift")
    return reason


def inspect(folder, data):
    need(set(data) == {"inputs", "decisions", "grades"}, "experiment_keys")
    inputs = data["inputs"]
    refs = originals.references(folder.parent)
    expected = parse((folder.parent / "v47/measurements.json").read_bytes())
    need(
        set(inputs) == {"sources", "image", "guest", "cases", "policy"}
        and pinned(folder) == inputs["policy"]
        and inputs["image"] == expected["image"]
        and inputs["sources"] == expected["sources"]
        and inputs["guest"].startswith("sha256:")
        and sha(inputs["guest"][7:])
        and inputs["guest"] != inputs["image"]
        and inputs["cases"] == study.roster()
        and data["grades"].keys() == data["decisions"].keys() == set(inputs["cases"]),
        "assignment",
    )
    result = {}
    for key in study.roster():
        job, arm = key.split("/")
        entry = data["decisions"][key]
        grade = data["grades"][key]
        status = grade["status"]
        initial = data["decisions"][job + "/full"].get("submission", {}).get("channels")
        if "issue" in entry:
            need(
                grade["issue"] == entry["issue"]
                and (
                    (
                        entry["issue"] == "missing_reference"
                        and arm == "obstacle"
                        and not initial
                        and status == "dependency"
                    )
                    or (status == "runtime_error" and entry["trace"]["closed"])
                ),
                "runtime_cause",
            )
            t = entry.get("trace", {})
            result[key] = dict(
                status=status,
                reason=entry["issue"],
                queries=t.get("attempts", 0),
                steps=None,
                submitted=False,
                lead_mm=None,
                vias=None,
                peak_frame=max(t.get("sent", []) + t.get("received", []), default=0),
            )
            continue
        block = region.obstruction(job, initial) if arm == "obstacle" else None
        need(canonical(entry["keepout"]) == canonical(block), "keepout_assignment")
        stats = conversation(job, arm, entry)
        sub = entry["submission"]
        if stats["submitted"]:
            need(sub["status"] == "proposed", "invalid_proposal")
            size = validate(job, sub["channels"])
            stats.update(lead_mm=size["lead_mm"], vias=size["vias"])
            reason = verify_native(job, entry, grade, refs, inputs["sources"][job.split("-")[0]])
        else:
            reason = sub["status"]
            need(
                status == ("budget_exhausted" if "budget" in reason else "declined")
                and grade == dict(status=status, issue=reason)
                and reason != "proposed",
                "refusal",
            )
        result[key] = dict(stats, status=status, reason=reason)
    return result
