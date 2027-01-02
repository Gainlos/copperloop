"""Replay every decision, circuit identity, numeric endpoint and saved SPICE observation."""

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..intake import screen
from ..intake.cohort import sha
from ..lineage import gateway
from ..transferlab.contract import need
from . import assembly, behavior, circuit, controls, native, orders, physical, simulation, study

POLICY = "055a98beea82969119b90313a0a93209a4e7fced03d61aa7861cde3bd9cf430d"


def pinned(folder):
    need(study.lock(folder) == POLICY, "comparator_protocol")
    return POLICY


def same(x, y):
    need(canonical(x) == canonical(y), "receipt_drift")


def guest(key, row):
    q = study.question(key)
    request = digest(canonical(q))
    need(row["request"] == request and row["trace"]["closed"] is True, "input")
    if "issue" in row:
        need(row["issue"] and "submission" not in row, "runtime_report")
        return
    plan = circuit.solve_input(q)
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
            environment=env, submission=plan, request=request, trace=trace, packets=[], queries=[]
        ),
    )
    w = plan["work"]
    need(0 <= w["used"] <= w["budget"] == orders.BUDGET, "budget")


def signature(design, damaged=False):
    parts = {"U1": design[0], "C1": "10nF" if damaged else "100nF", "J1": "Monitor"}
    parts.update({f"R{i}": f"{v}k" for i, v in enumerate(design[1:], 1) if v})
    pins = {(r, str(i)): n for r in parts for i, n in enumerate(physical.WIRING[r], 1)}
    mapping = {r: (physical.footprint(r), value) for r, value in parts.items()}
    return digest(canonical([mapping, sorted(screen.groups(pins))]))


def engine(pcb, design, issue=None):
    measured = pcb["engine"]
    damaged = issue == "wrong_board_part"
    count = 7 if design[-1] else 6
    schema = signature(design)
    layout = signature(design, damaged)
    same(
        measured["structure"],
        dict(
            parts=count,
            linked=count,
            nets=5,
            unmatched=0,
            changed=int(damaged),
            differences=0,
            circuit_sha256=schema,
            layout_sha256=layout,
        ),
    )
    need(sha(measured["saved"]) and sha(measured["diagnostics"]), "native_digests")
    counts = {k: dict.fromkeys(screen.LEVELS, 0) for k in screen.GROUPS}
    kinds = {}
    if issue == "removed_trace":
        counts["opens"]["error"] = 1
        kinds["unconnected_items"] = 1
    elif damaged:
        counts["parity"]["warning"] = 1
        kinds["footprint_symbol_mismatch"] = 1
    same(measured["violations"], counts)
    same(measured["types"], kinds)
    if kinds:
        same(pcb, dict(engine=measured, issue="diagnostics"))
        return
    same(measured["diagnostics"], digest(canonical({k: [] for k in screen.GROUPS})))
    extra = bool(design[4])
    shape = dict(
        segments=30 if extra else 28,
        vias=3,
        lead_mm=2.05,
        length_mm=80.823566 if extra else 76.523566,
        pads=19 if extra else 17,
        filled=1,
    )
    wanted = dict(
        engine=measured,
        geometry=shape,
        design=design,
        drive="open_collector" if design[0] == orders.TARGET else "output",
    )
    if issue == "wrong_bom":
        wanted["issue"] = "procurement"
    same(pcb, wanted)


def grade(job, files, record):
    tags = orders.labels(job)
    need(record["job"] == job and record["submitted"] == fingerprint(files), "submission")
    header = dict(job=job, submitted=record["submitted"])
    if "physical" not in record:
        need(record["issue"], "missing_record")
        same(record, dict(header, status="unresolved", issue=record["issue"]))
        return
    pcb = record["physical"]
    if "issue" in pcb:
        known = controls.assignments()
        labels = [
            k for k in ("removed_trace", "wrong_board_part", "wrong_bom") if known[k][1] == files
        ]
        need(len(labels) == 1, "unexpected_physical_failure")
        engine(pcb, [orders.TARGET, 100, 100, 330, 10], labels[0])
        same(record, dict(header, status="physical_failure", physical=pcb))
        return
    design = pcb["design"]
    need(assembly.emit(design) == files, "recovered_design")
    engine(pcb, design)
    same(sorted(record["responses"]), tags)
    for tag, response in record["responses"].items():
        model = behavior.assess(design, *orders.FIXTURES[tag])
        sim = response["simulation"]
        same(response, dict(model=model, simulation=sim, status=orders.verdict(model, sim)))
        req = native.witnesses(model)
        need(len(req) == 17 and simulation.audit(req, sim), "trajectory_replay")
        for r in req:
            same(r["prediction"], behavior.scalar(r["corner"]))
    same(record, dict(header, physical=pcb, status="measured", responses=record["responses"]))


def inspect(folder, data):
    need(data.keys() == {"inputs", "decisions", "assignments", "grades"}, "shape")
    meta = data["inputs"]
    need(
        meta["policy"] == pinned(folder)
        and meta["cases"] == study.roster()
        and meta["guest"] != meta["image"]
        and all(k.startswith("sha256:") and sha(k[7:]) for k in (meta["guest"], meta["image"])),
        "inputs",
    )
    rows = data["decisions"]
    same(sorted(rows), sorted(study.roster()))
    for key, row in rows.items():
        guest(key, row)
    jobs, copies = study.queue(rows)
    same(jobs, data["assignments"])
    need(data["grades"].keys() == copies.keys(), "native_coverage")
    for pin, (job, files) in copies.items():
        grade(job, files, data["grades"][pin])
