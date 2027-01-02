"""Audit stored assignments, measurement gates and paired delivery outcomes."""

from collections import Counter
from math import isclose, isfinite

from ..blind.workorder import canonical, digest, parse
from ..intake import cohort, screen
from . import board, controls, electrical, exporter, originals, preservation, spice, study, worker
from .contract import JOBS, need, validate

POLICY = "905741f02b04e5cbce5485c7e9630bea2340fe7c84c5bd3f8d3d9dcc8113042e"
INVALID = {
    "original": "unchanged",
    "rule": "rule_change",
    "bill": "bill_mismatch",
    "schematic": "unaccounted_edits",
    "library": "unaccounted_edits",
}
ARCHIVE = ("protocol.json", "measurements.json", "repeat.json", "summary.json")


def check_copper(report, job, channels):
    need(
        report["limits"]
        == dict(xor_mm2=preservation.XOR_MM2, hausdorff_mm=preservation.BOUNDARY_MM),
        "copper_threshold",
    )
    geom = board.geometry(list(JOBS[job]), channels)
    delta = Counter(
        footprint=3 * len(channels),
        segment=sum(len(t["points"]) - 1 for t in geom["tracks"]),
        via=len(geom["vias"]),
    )
    need(
        not report["removed"]
        and Counter(report["added"]) == delta
        and Counter(report["candidate"]) == Counter(report["original"]) + delta,
        "object_counts",
    )
    checks = dict(
        original_objects=True,
        allowed_additions=True,
        zone_definitions=True,
        non_ground_keys=True,
        non_ground_topology=True,
        non_ground_area=True,
        non_ground_boundary=True,
    )
    identities = set()
    for area in report["copper"]:
        pair = (area["net"], area["layer"])
        need(
            pair[0] != "GND" and pair not in identities and pair[1] in ("B.Cu", "F.Cu"),
            "plane_identity",
        )
        identities.add(pair)
        for k in ("old", "new"):
            shape = area[k]
            need(
                shape["components"] == len(shape["holes_per_component"])
                and shape["holes"] == sum(shape["holes_per_component"]),
                "plane_topology",
            )
        nums = [
            area[k]
            for k in ("added_mm2", "removed_mm2", "old_mm2", "new_mm2", "xor_mm2", "hausdorff_mm")
        ]
        need(all(type(x) in (float, int) and x >= 0 and isfinite(x) for x in nums), "area_range")
        added, removed, old, new, xor, distance = nums
        need(
            isclose(added + removed, xor, abs_tol=1e-10)
            and isclose(old - removed + added, new, abs_tol=1e-9),
            "plane_area",
        )
        for metric, ok in (
            ("area", xor <= preservation.XOR_MM2),
            ("boundary", distance <= preservation.BOUNDARY_MM),
            ("topology", area["old"] == area["new"]),
        ):
            need(area[metric + "_ok"] is ok, "plane_metric")
            checks["non_ground_" + metric] &= ok
    need(len(identities) == (5 if job.startswith("PWR10") else 0), "plane_inventory")
    need(
        canonical(checks) == canonical(report["checks"])
        and report["passed"] is all(checks.values()),
        "preservation_summary",
    )
    return all(checks.values())


def readback(job, row, intake, channels, record):
    before, after = record["before"], record["after"]
    for data in (before, after):
        cohort.validate(
            row,
            dict(
                id=row["id"],
                issue=None,
                saved_sha256=data["saved"],
                structure=data["structure"],
                violations=data["violations"],
            ),
        )
        need(
            cohort.sha(data["diagnostics"])
            and sum(data["types"].values())
            == sum(sum(levels.values()) for levels in data["violations"].values()),
            "diagnostic_record",
        )
    need(
        before["structure"] == intake["structure"]
        and before["violations"] == intake["violations"]
        and not screen.blockers(before)
        and before["saved"] != after["saved"],
        "original_result",
    )
    need(
        after["structure"]["linked"] == before["structure"]["linked"] + 3 * len(channels)
        and after["structure"]["nets"] == before["structure"]["nets"] + len(channels),
        "extra_monitor",
    )
    checks = dict(
        native=not screen.blockers(after),
        diagnostics=before["diagnostics"] == after["diagnostics"],
        protected=check_copper(record["preservation"], job, channels),
        netlist=True,
        components=True,
        wiring=True,
        via=True,
    )
    if all(checks.values()):
        checks.update(added=True, bill=True)
        need(
            record.get("channels")
            == [{k: v[k] for k in ("series_k", "shunt_k")} for v in channels],
            "observed_assignment",
        )
    else:
        need("channels" not in record, "incomplete_readback")
    need(canonical(checks) == canonical(record["checks"]), "physical_gates")
    return all(checks.values())


def inspect(folder, data, *, lock=study.lock, policy=POLICY):
    need(
        data["policy"] == lock(folder) == policy
        and data["image"].startswith("sha256:")
        and cohort.sha(data["image"][7:]),
        "policy_binding",
    )
    refs = originals.references(folder.parent)
    need(
        set(data) == {"image", "policy", "sources", "submissions", "participants", "cases"}
        and refs.keys() == data["sources"].keys()
        and JOBS.keys() == data["participants"].keys()
        and data["cases"].keys()
        == data["submissions"].keys()
        == {job + "/" + n for job in JOBS for n in controls.roster(job)},
        "roster",
    )
    for project, (_, files, _) in refs.items():
        need(
            digest(canonical({r["path"]: r["sha256"] for r in files["files"]}))
            == data["sources"][project],
            "original_source",
        )
    old = {}
    results = {}
    for job, selection in data["participants"].items():
        params = selection["selection"]
        work = selection["placement"]
        need(
            params["used"] == params["budget"] == 289
            and params["kind"] == job.split("-")[1]
            and params["complete"]
            and 0 < work["used"] == sum(work["work"].values()) <= work["budget"] == 131072,
            "search_work",
        )
        need(work["status"] == "proposed" and selection["channels"], "missing_selection")
        source = job.split("-")[0]
        row, _, intake = refs[source]
        pristine = data["sources"][source]
        for name in controls.roster(job):
            key = job + "/" + name
            result = data["cases"][key]
            value = data["submissions"][key]
            need(cohort.sha(value) and result["submitted"] == value, "unbound_design")
            status = result["status"]
            if name in INVALID:
                need(
                    (name == "original") == (pristine == value)
                    and result
                    == dict(status="invalid_delivery", submitted=value, issue=INVALID[name]),
                    "delivery_gate",
                )
                results[key] = dict(status=status, issue=result["issue"])
                continue
            if set(result) == {"status", "submitted", "issue"}:
                need(status == "unresolved" and result["issue"], "worker_error")
                results[key] = dict(status=status, issue=result["issue"])
                continue
            actual = controls.variant(job, name, selection["channels"])
            receipt = dict(
                job=job,
                submitted=value,
                source=pristine,
                plan=digest(canonical(dict(job=job, channels=actual))),
                bom=digest(exporter.order(job, actual)),
                size=validate(job, actual),
            )
            need(canonical(result["receipt"]) == canonical(receipt), "controlled_design")
            rec = result["physical"]
            need(old.setdefault(source, rec["before"]) == rec["before"], "inconsistent_original")
            good = readback(job, row, intake, actual, rec)
            fields = {"status", "receipt", "submitted", "physical"}
            if not good:
                need(status == "physical_failure" and set(result) == fields, "physical_decision")
                results[key] = dict(
                    status=status,
                    checks=rec["checks"],
                    opens=rec["after"]["violations"]["opens"]["error"],
                    compromised=[
                        a["net"]
                        for a in rec["preservation"]["copper"]
                        if not a["area_ok"] or not a["boundary_ok"]
                    ],
                )
                continue
            report = result["analysis"]
            need(
                report["kind"] == job.split("-")[1]
                and report["channels"] == rec["channels"]
                and electrical.audit(report),
                "electrical_binding",
            )
            if not report["extrema"]:
                need(status == "unresolved" and result["issue"] == "no_extrema", "empty_evidence")
                results[key] = dict(status=status, issue=result["issue"])
                continue
            check = result["spice"]
            need(
                set(result) == fields | {"spice", "analysis"}
                and spice.audit(electrical.spice_cases(report), check)
                and status == worker.verdict(report, check),
                "engine_binding",
            )
            results[key] = dict(
                status=status,
                failed=report["failed"],
                unresolved=report["unresolved"],
                spice=check["status"],
                errors=check["errors"],
                extrema=check["case_count"],
                counts=report["counts"],
            )
    return results


def matches(key, v):
    job, name = key.split("/")
    if controls.roster(job)[name] != v["status"]:
        return False
    if name == "electrical":
        return v["failed"] == (["cc.spread"] if job.endswith("-cc") else ["ch0.settling"])
    if name == "open":
        return v["opens"] > 0
    if name == "short":
        return all(f"ch{i}.short" in v["failed"] for i in range(2))
    if name == "plane":
        return (
            v["checks"]["native"] and not v["checks"]["protected"] and v["compromised"] == ["/VBUS"]
        )
    if name == "outage":
        return v.get("errors") == {"engine": "ngspice_missing"} and not v["failed"]
    return True


def compare(folder, a, b):
    return combine(a, b, inspect(folder, a), inspect(folder, b))


def combine(a, b, first, second):
    same_inputs = all(
        a[k] == b[k] for k in ("image", "policy", "sources", "submissions", "participants")
    )
    result = {}
    for k, v in first.items():
        same = (
            same_inputs and v == second[k] and canonical(a["cases"][k]) == canonical(b["cases"][k])
        )
        result[k] = v if same else dict(status="unresolved", issue="disputed_record")
    controls_ok = {k: matches(k, v) for k, v in result.items() if not k.endswith("/participant")}
    jobs = {job: result[job + "/participant"] for job in JOBS}
    same = canonical(a) == canonical(b)
    return dict(
        totals=dict(
            projects=len(a["sources"]),
            orders=len(JOBS),
            products_held_out=0,
            model_calls=0,
            fixtures=2,
            attempts=len(result),
            identical=same,
            participant_pass=sum(v["status"] == "pass" for v in jobs.values()),
            validated_controls=sum(controls_ok.values()),
            controls=len(controls_ok),
            statuses=dict(Counter(v["status"] for v in result.values())),
            calibrated=same and all(controls_ok.values()),
        ),
        controls=controls_ok,
        cases=result,
    )


def load(folder):
    need(
        digest((folder / "results.lock").read_bytes())
        == "c1beb86eb7b49174b20f6a68e4a6dde1d4d3bac702dadd411ac55bc990e28ab1",
        "incident_lock",
    )
    raw = {k: (folder / k).read_bytes() for k in ARCHIVE}
    need(
        (folder / "results.lock").read_bytes() == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_lock",
    )
    data = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(data) == raw["summary.json"], "totals_drift")
    return data
