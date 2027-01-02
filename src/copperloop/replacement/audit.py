"""Replay verified CSV, KiCad, ngspice and geometric evidence for the production study."""

from collections import Counter
from xml.etree.ElementTree import ParseError

from ..design.grade import hashes
from ..functional import spice
from ..functional.calibration import TARGET
from ..functional.fixture import InvalidArtifact
from ..functional.grade import write_json
from ..indicator import electrical, layout, physical
from ..indicator.spec import ORDERS
from ..suite.audit import read
from ..suite.pack import digest, require
from . import assembly, assessment, grade, spec, study

FAILURES = {
    "unchanged": ["stock"],
    "cheapest": ["L01/contacts", "L02/contacts", "L03/contacts"],
    "local": ["stock"],
    "sequential": ["budget"],
    "joint": [],
    "perpendicular": ["L02/contacts"],
    "backwards": ["L02/on", "L02/polarity"],
    "height": ["L01/height"],
    "rating": ["L01/led_rating"],
    "contacts": ["L01/contacts"],
    "scarce": ["stock"],
    "over_budget": ["budget"],
    "dim": ["L02/on"],
}


def pristine(root):
    data = {}
    for k, order in ORDERS.items():
        board = root / k / order.project.source["source"]["board"].split("/", 1)[1]
        data[k] = (board, physical.baseline(order, board), layout.scene(board))
    return data


def measurements(key, choice, folder, lands):
    sku, angle = choice
    part = spec.CATALOG[sku]
    fit = assembly.fit(lands, part, angle, crosscheck=True)
    if not fit["landed"]:
        require(
            not any((folder / name).exists() for name in ("branch.log", "branch.cir")),
            "blocked_connection_was_simulated",
        )
        return None
    text, probes = electrical.deck(
        ORDERS[key], part.bin_id, spec.BASES[key]["patch"]["resistor"], fit["reverse"]
    )
    require((folder / "branch.cir").read_bytes() == text.encode("ascii"), "circuit")
    return [
        v
        for *_, v in spice.measurements((folder / "branch.log").read_text(encoding="utf8"), probes)
    ]


def replay(arm, assignment, evidence):
    if "issue" in evidence:
        require(evidence["issue"] in ("missing", "runtime_error", "archive_error"), "issue")
        return dict(
            status=evidence["issue"], passed=None, accepted=False, reason=evidence.get("reason")
        )
    if arm == "unlinked":
        require(evidence == {"reason": "unlinked_order"}, "invalid_pair")
        return dict(
            status="invalid_artifact", passed=False, accepted=True, failed=["unlinked_order"]
        )
    require(evidence.keys() == ORDERS.keys(), "lot_coverage")
    boards = {}
    for key, record in evidence.items():
        require(
            record["saved_sha256"] == spec.BASES[key]["saved_sha256"]
            and record["pads"] == assembly.expected(key)
            and record["resistor"] == spec.BASES[key]["patch"]["resistor"],
            "changed_assembly",
        )
        result = assessment.branch(
            key, *assignment[key], record["pads"], values=record["values"], crosscheck=True
        )
        require(result["values"] == record["values"], "missing_values")
        boards[key] = result
    result = assessment.verdict(assignment, boards)
    result["accepted"] = not result["conflicts"] and result["failed"] == FAILURES[arm]
    return result


def intake(folder, arm, assignment, prepared):
    output = folder / "evidence"
    if not (output / "grade.json").is_file():
        return {"issue": "missing"}
    record = read(output / "grade.json")
    require(
        record["protocol"] == spec.PROTOCOL
        and record["task"] == spec.KEY
        and record["requirements_sha256"] == digest(spec.public()),
        "identity",
    )
    if record["status"] == "runtime_error":
        return dict(issue="runtime_error", reason=record.get("reason"))
    require(record["artifacts"] == hashes(output), "files")
    try:
        actual, submitted = assembly.read(folder)
    except InvalidArtifact as exc:
        require(
            arm == "unlinked"
            and record["status"] == "invalid_artifact"
            and record["passed"] is False
            and record["reason"] == str(exc),
            "rejection",
        )
        return dict(reason=str(exc))
    require(
        assignment == actual
        and submitted == record["submitted_sha256"]
        and record["engines"] == TARGET,
        "assignment",
    )
    evidence = {}
    for key in ORDERS:
        project = output / key
        state = grade.inspect(key, prepared, project, replay=True)
        require(state == record["physical"][key], "physical")
        values = measurements(key, assignment[key], project, state["pads"])
        evidence[key] = dict(**state, values=values)
    result = replay(arm, assignment, evidence)
    require(all(result[k] == record[k] for k in result if k != "accepted"), "grade")
    return evidence


def summarize(data):
    plan = study.plan()
    require(
        data["plan"] == dict(**plan, engines=TARGET)
        and data["trials"].keys() == plan["assignments"].keys(),
        "plan",
    )
    rows = []
    for arm, assignment in plan["assignments"].items():
        x = replay(arm, assignment, data["trials"][arm])
        boards = x.pop("boards", {})
        if boards:
            x["lots"] = {
                k: {field: v for field, v in branch.items() if field != "values"}
                for k, branch in boards.items()
            }
        rows.append(dict(arm=arm, **x))
    return dict(
        protocol=spec.PROTOCOL,
        task=spec.KEY,
        models=0,
        engines=TARGET,
        work_orders=1,
        projects=len(ORDERS),
        trials=rows,
        census=assessment.census(),
        status=dict(Counter(row["status"] for row in rows)),
        accepted=all(row["accepted"] for row in rows),
        conflicts=sum(row.get("conflicts", 0) for row in rows),
        passed=sum(row["passed"] is True for row in rows),
        failed_tasks=sum(row["passed"] is False for row in rows),
        ungraded=sum(row["passed"] is None for row in rows),
        physical_boards=sum(len(row.get("lots", {})) for row in rows),
        blocked=sum(
            not b["gates"]["contacts"] for row in rows for b in row.get("lots", {}).values()
        ),
        measurements=sum(row.get("measurements", 0) for row in rows),
        evidence_sha256=digest(data),
    )


def audit(root, out):
    require(not out.resolve().is_relative_to(root.resolve()), "Use a separate archive")
    plan = read(root / "plan.json")
    require(plan == dict(**study.plan(), engines=TARGET), "plan")
    prepared = pristine(root / "original")
    trials = {}
    for arm, assignment in plan["assignments"].items():
        try:
            evidence = intake(root / arm, arm, assignment, prepared)
        except (
            OSError,
            ValueError,
            RuntimeError,
            TypeError,
            AttributeError,
            IndexError,
            KeyError,
            ParseError,
        ) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__
            )
            evidence = dict(issue="archive_error", reason=reason)
        trials[arm] = evidence
    data = dict(plan=plan, trials=trials)
    result = summarize(data)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "evidence.json", data)
    write_json(out / "summary.json", result)
    return result


def check(folder):
    outcome = summarize(read(folder / "evidence.json"))
    require(digest(outcome) == digest(read(folder / "summary.json")), "changed_summary")
    return outcome
