"""Recompute passes from the saved assignments and independent circuit evidence."""

import math

from ..blind.workorder import canonical, digest
from ..intake.cohort import sha
from ..lineage import gateway
from ..transferlab import audit, electrical, exporter, spice
from ..transferlab.contract import need, validate
from . import analytic, instrument, native, participant, study
from . import contract as c


def close(a, b, eps=3e-10):
    return type(a) in (float, int) and math.isfinite(a) and abs(a - b) <= eps


def choices(orders, decisions):
    need(
        decisions.keys() == {name + "-" + arm for name in orders for arm in c.ARMS}, "decision_keys"
    )
    env = dict(
        readable=[],
        uid=65532,
        empty=True,
        modules=sorted(study.bundle()),
        package=False,
        project=False,
    )
    calculated = {}
    for key, order in orders.items():
        for arm in c.ARMS:
            trial = decisions[key + "-" + arm]
            if "issue" in trial:
                need(
                    set(trial) == {"trace", "issue"}
                    and type(trial["issue"]) is str
                    and trial["issue"].isidentifier(),
                    "runtime_failure",
                )
                continue
            given = c.request(order, arm)
            answer = trial["submission"]
            trace = dict(
                phase="done",
                sent=[len(gateway.wire(dict(mode="input", input=given)))],
                received=[
                    len(gateway.wire(dict(environment=env))),
                    len(gateway.wire(dict(submission=answer))),
                ],
                attempts=0,
                returned=0,
                closed=True,
                exit=0,
            )
            need(
                canonical(trial)
                == canonical(
                    dict(environment=env, queries=[], packets=[], submission=answer, trace=trace)
                ),
                "input_transport",
            )
            fingerprint = canonical(given)
            if fingerprint not in calculated:
                calculated[fingerprint] = participant.solve_input(given)
            expected = calculated[fingerprint]
            if expected["status"] != "proposed":
                need(canonical(answer) == canonical(expected), "withheld")
                continue
            c.applied(order, answer["channels"], answer["schedule"])
            actual = answer["diagnostics"]
            diagnostics = expected["diagnostics"]
            need(
                canonical(answer | dict(diagnostics=diagnostics)) == canonical(expected)
                and actual.keys() == diagnostics.keys()
                and actual["old"] == diagnostics["old"]
                and all(
                    close(actual[k], diagnostics[k], 1e-7)
                    for k in ("max_error", "max_kick", "slack")
                ),
                "proposal_replay",
            )


def probe(kind, channel, fixture, record):
    need(
        record.keys() == {"fixture", "analysis", "check"}
        and canonical(record["fixture"]) == canonical(fixture),
        "load_identity",
    )
    report = record["analysis"]
    direct = analytic.assess(kind, channel, fixture["schedule"])
    need(
        report.keys() == direct.keys()
        and type(report["trials"]) is int
        and report["trials"] == direct["trials"]
        and c.good(report) == c.good(direct)
        and report["witnesses"].keys() == {"error", "kick"},
        "corners",
    )
    for metric in ("error", "kick"):
        k = "max_" + metric
        need(close(report[k], direct[k]), "peak")
        stored, expected = (r["witnesses"][metric] for r in (report, direct))
        need(
            canonical(stored | dict(samples=[])) == canonical(expected | dict(samples=[])),
            "endpoint",
        )
        scalar = analytic.scalar(stored)
        need(
            all(
                close(x, y, 2e-10)
                for xs, ys in zip(stored["samples"], scalar, strict=True)
                for x, y in zip(xs, ys, strict=True)
            ),
            "witness_replay",
        )
    test = record["check"]
    need(instrument.audit(native.trials(report), test), "invalid_transient")
    if test["status"] != "confirmed":
        return "unresolved"
    return "pass" if c.good(report) else "failed"


def scope(change, job, root, plans, initial, source, paths, active):
    need(
        change.keys() == {"initial", "receipt", "scope"} and change["initial"] == initial,
        "initial_identity",
    )
    submitted = change["receipt"]["submitted"]
    expected = dict(
        source=source,
        job=job,
        submitted=submitted,
        bom=digest(exporter.order(job, plans)),
        plan=digest(canonical(dict(job=job, channels=plans))),
        size=validate(job, plans),
    )
    need(sha(submitted) and canonical(expected) == canonical(change["receipt"]), "receipt")
    edits = [
        dict(
            ref=f"R{701 + 2 * active + j}",
            field=k,
            before_k=root[active][k],
            after_k=plans[active][k],
        )
        for j, k in enumerate(c.PARTS)
        if root[active][k] != plans[active][k]
    ]
    need((initial != submitted) is bool(edits), "scope_change")
    check = change["scope"]
    name = "changed" if edits else "unchanged"
    files = check["files"]
    need(
        canonical(check)
        == canonical(dict(status=name, passed=True, changes=edits, files=files, issue=None)),
        "scope_gate",
    )
    expected_paths = (
        sorted([paths["pcb"], paths["schematic"], exporter.BOM, exporter.DESIGN]) if edits else []
    )
    need([f["path"] for f in files] == expected_paths, "scope_files")
    for f in files:
        old, new = f["before_sha256"], f["after_sha256"]
        need(
            sha(old)
            and sha(new)
            and old != new
            and f["refs"] == [v["ref"] for v in edits]
            and set(f) == {"refs", "path", "before_sha256", "after_sha256"},
            "scope_hashes",
        )
        if f["path"] == exporter.BOM:
            need(old == digest(exporter.order(job, root)) and new == expected["bom"], "bill")
        if f["path"] == exporter.DESIGN:
            need(
                old == digest(canonical(dict(job=job, channels=root))) and new == expected["plan"],
                "manifest",
            )
    return expected


def board_measurement(job, source, plans, receipt, result):
    need(
        result.keys() == {"board", "submitted", "loads"}
        and result["submitted"] == receipt["submitted"],
        "measurement_input",
    )
    old = result["board"]
    row, _, intake = source
    need(canonical(receipt) == canonical(old["receipt"]), "native_identity")
    checked = audit.readback(job, row, intake, plans, old["physical"])
    if not checked:
        need(old["status"] == "physical_failure" and not result["loads"], "physical_gate")
        return "physical_failure"
    original = old["analysis"]
    need(
        original["kind"] == job.split("-")[1]
        and original["channels"] == old["physical"]["channels"]
        and electrical.audit(original)
        and spice.audit(electrical.spice_cases(original), old["spice"]),
        "port_replay",
    )
    need(old.keys() == {"status", "analysis", "spice", "physical", "receipt"}, "old_fields")
    status = (
        "unresolved"
        if old["spice"]["status"] != "confirmed" or original["status"] == "unresolved"
        else ("pass" if original["status"] == "passed" else "electrical_failure")
    )
    need(old["status"] == status and (status == "pass" or not result["loads"]), "old_gate")
    return status


def measurements(previous, refs, plans, roster, records):
    need(roster.keys() == records.keys(), "assembly_keys")
    flights = {}
    snapshots = {}
    for label, group in roster.items():
        item = records[label]
        need(set(item) == {"change", "measurement"}, "build_record")
        job = group["job"]
        identifier, kind = job.split("-")
        source = refs[identifier]
        root = plans[job]
        design = [pos | ch for pos, ch in zip(root, group["channels"], strict=True)]
        submitted = previous["submissions"][job + "/participant"]
        receipt = scope(
            item["change"],
            job,
            root,
            design,
            submitted,
            previous["sources"][identifier],
            source[0],
            group["active"],
        )
        result = item["measurement"]
        if "issue" in result:
            need(
                result.keys() == {"issue", "status"}
                and result["status"] == "unresolved"
                and type(result["issue"]) is str,
                "runtime_issue",
            )
            status = "unresolved"
        else:
            status = board_measurement(job, source, design, receipt, result)
        if status != "pass":
            for k in group["loads"]:
                flights[k] = dict(status=status)
            continue
        observed = result["board"]["physical"]
        old = previous["cases"][job + "/participant"]["physical"]
        need(
            observed["before"] == old["before"] and observed["preservation"] == old["preservation"],
            "upstream_scope",
        )
        unchanged = not item["change"]["scope"]["changes"]
        saved = observed["after"]["saved"]
        need(
            (saved == old["after"]["saved"]) == unchanged
            and snapshots.setdefault(saved, label) == label,
            "saved_binding",
        )
        # Both structure signatures include the resistor values, even when the
        # copper has not moved. Their equality alone is not a geometry test.
        old_struct = old["after"]["structure"]
        new_struct = observed["after"]["structure"]
        signatures = ("circuit_sha256", "layout_sha256")
        need(
            new_struct["circuit_sha256"] == new_struct["layout_sha256"]
            and all((new_struct[f] == old_struct[f]) == unchanged for f in signatures)
            and (new_struct | {f: old_struct[f] for f in signatures}) == old_struct
            and (observed["after"] | dict(saved=None, structure=None))
            == (old["after"] | dict(saved=None, structure=None)),
            "structure_change",
        )
        loads = result["loads"]
        need(loads.keys() == group["loads"].keys(), "load_roster")
        board = result["board"]["physical"]
        for k, fixture in group["loads"].items():
            record = loads[k]
            status = probe(kind, board["channels"][fixture["active"]], fixture, record)
            info = record["analysis"]
            need(k not in flights, "load_collision")
            flights[k] = dict(
                status=status,
                board=board["after"]["saved"],
                max_error=info["max_error"],
                max_kick=info["max_kick"],
                trials=info["trials"],
                simulations=len(record["check"]["measurements"]),
                max_difference=record["check"]["max_abs_error"],
            )
    return flights
