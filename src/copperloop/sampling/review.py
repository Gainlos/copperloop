"""Audit the frozen native evidence. No engine invocation or regrading."""

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..intake.cohort import sha
from ..lineage import gateway
from ..multiplex import limits, replay, validation
from ..transferlab.contract import need
from . import contract, dynamic, participant, study, switch

POLICY = "19dcfcdf876ed1d331edcbfc95a694360de146eed5134cdc734259e2db653611"


def pinned(folder):
    need(study.lock(folder) == POLICY, "sample_protocol")
    return POLICY


def same(a, b):
    need(canonical(a) == canonical(b), "evidence_mismatch")


def guest(key, row):
    q = study.question(key)
    need(row["request"] == digest(canonical(q)) and row["trace"]["closed"] is True, "session")
    if "issue" in row:
        need(row["issue"] and "submission" not in row, "session_error")
        return
    plan = participant.solve_input(q)
    env = dict(
        empty=True,
        modules=sorted(study.bundle()),
        uid=65532,
        package=False,
        project=False,
        readable=[],
    )
    trace = dict(
        attempts=0,
        returned=0,
        closed=True,
        exit=0,
        phase="done",
        sent=[len(gateway.wire(dict(mode="input", input=q)))],
        received=[
            len(gateway.wire(dict(environment=env))),
            len(gateway.wire(dict(submission=plan))),
        ],
    )
    same(
        row,
        dict(
            environment=env,
            submission=plan,
            request=digest(canonical(q)),
            trace=trace,
            packets=[],
            queries=[],
        ),
    )
    w = plan["work"]
    need(
        0 <= w["used"] <= study.BUDGET == w["budget"]
        and sum(w.get(k, 0) for k in ("midpoint", "corners", "placements", "acquisitions"))
        == w["used"],
        "units",
    )


def replay_measurement(saved, sim, static, schedule):
    pcb = static["physical"]
    data = dynamic.assess(
        "balanced", pcb["design"], static["extra_pf"], pcb["thresholds"], schedule
    )
    cases = [saved["witnesses"][k] for k in ("error", "margin")]
    need(switch.audit(cases, sim), "switch_evidence")
    same(
        set_fields(saved, "witnesses", "max_error", "min_margin"),
        set_fields(data, "witnesses", "max_error", "min_margin"),
    )
    for k in ("max_error", "min_margin"):
        replay._near(saved[k], data[k], 64, 1.0)
    same(sorted(saved["witnesses"]), ["error", "margin"])
    for name, case in saved["witnesses"].items():
        expected = data["witnesses"][name]
        same(set_fields(case, "corner", "samples"), set_fields(expected, "corner", "samples"))
        # The static replay checks all physical inputs including the corner ID.
        replay._corner(limits.BALANCED, dict(case["corner"], targets=[]), expected["corner"], [])
        need("targets" not in case["corner"], "corner_targets")
        for rows in (expected["samples"], dynamic.measure_case(case)):
            for pair, want in zip(case["samples"], rows, strict=True):
                for value, v in zip(pair, want, strict=True):
                    replay._near(value, v, 64, 1.0)
    same(contract.decision(saved, sim), contract.decision(data, sim))


def set_fields(row, *excluded):
    return {k: v for k, v in row.items() if k not in excluded}


def grade(job, files, record):
    order, version = job.split("/")
    hold, deadline, _ = contract.ORDERS[order]
    need(record["job"] == job and record["submitted"] == fingerprint(files), "delivery")
    if "static" not in record:
        need(record["status"] == "unresolved" and record["issue"], "worker_result")
        same(sorted(record), ["issue", "job", "status", "submitted"])
        return
    static = record["static"]
    base = set_fields(files, contract.ROM)
    validation.inspect_grade("balanced/" + version, base, static)
    required = {"static", "status", "job", "submitted"}
    status = static["status"]
    if status == "pass" and static["physical"]["thresholds"] != list(contract.CUTS):
        status = "fixed_decoder"
    if status == "pass":
        cpu = contract.read(files.get(contract.ROM, b""), deadline)
        same(cpu, record["controller"])
        required.add("controller")
        status = cpu["status"]
        if status == "pass":
            required.update(("measurement", "simulation"))
            replay_measurement(
                record["measurement"],
                record["simulation"],
                static,
                contract.timing(hold, cpu["timing"]),
            )
            status = contract.decision(record["measurement"], record["simulation"])
    need(record.keys() == required and status == record["status"], "grade")


def inspect(folder, data):
    need(data.keys() == {"inputs", "decisions", "assignments", "grades"}, "shape")
    inputs = data["inputs"]
    need(
        inputs["policy"] == pinned(folder)
        and inputs["cases"] == study.roster()
        and inputs["guest"] != inputs["image"]
        and all(k.startswith("sha256:") and sha(k[7:]) for k in (inputs["guest"], inputs["image"])),
        "header",
    )
    rows = data["decisions"]
    same(sorted(rows), sorted(study.roster()))
    for key, row in rows.items():
        guest(key, row)
    jobs, copies = study.queue(rows)
    same(data["assignments"], jobs)
    need(data["grades"].keys() == copies.keys(), "coverage")
    for ident, (job, files) in copies.items():
        grade(job, files, data["grades"][ident])
