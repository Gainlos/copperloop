"""Judge closed artifacts independently of any participant check or ranking."""

from time import monotonic

from ..blind.workorder import canonical, digest, parse
from ..expansion import audit as expansion_audit
from ..expansion import physical, reviewed
from ..functional.grade import engines
from ..replacement import assembly, assessment
from ..replacement import audit as lot_audit
from ..replacement import grade as lots
from ..replacement import spec as stock
from ..revision import core
from ..suite.pack import require
from . import exercise, review


def closed(path):
    data = parse((path / "closure.json").read_bytes())
    require(canonical(data["plan"]) == canonical(exercise.contract()), "changed_plan")
    expected = {f"{key}/{name}" for key, names in exercise.DRAFTS.items() for name in names}
    require(set(data["inputs"]) == expected, "missing_drafts")
    for item in expected:
        raw = review.files(path / item)
        require(
            set(raw) == review.SUBMISSION[item.split("/")[0]]
            and review.fingerprint(raw) == data["inputs"][item]["input_sha256"],
            "changed_draft",
        )
    return data


def supply(source, out):
    patch, identity = physical.read_patch(source / "patch.json")
    result = reviewed.evaluate(source / "patch.json", out)
    if result["status"] == "runtime_error":
        return {"issue": "runtime_error"}
    reviewed.check(out)
    before = physical.original(out / "evidence/before", replay=True)
    record = expansion_audit.intake(out, patch, before)
    require("issue" not in record, "unverified_supply")
    return dict(
        input=(source / "patch.json").read_text(),
        record=record,
        submitted=identity,
        probes=result["probes"],
    )


def replacement(source, out, demos, prepared):
    assignment, submitted = assembly.read(source)
    out.mkdir()
    folder = out / "evidence"
    report = lots.evaluate(demos, source, folder, prepared=prepared)
    if report["status"] == "runtime_error":
        return {"issue": "runtime_error"}
    require(submitted == report["submitted_sha256"], "csv_drift")
    records = {}
    for key, choice in assignment.items():
        state = lots.inspect(key, prepared, folder / key, replay=True)
        require(state == report["physical"][key], "physical_drift")
        currents = lot_audit.measurements(key, choice, folder / key, state["pads"])
        records[key] = dict(**state, values=currents)
    payload = dict(
        input={k: v.decode("ascii") for k, v in review.files(source).items()}, record=records
    )
    expected = read_lots(payload)
    require(all(report[k] == v for k, v in expected.items()), "lot_verdict_drift")
    return payload


def read_lots(data):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    require(set(data["input"]) == set(assembly.FILES), "manifest_names")
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "order"
        core._write_snapshot(root, {k: v.encode("ascii") for k, v in data["input"].items()})
        assignment, _ = assembly.read(root)
    boards = {}
    for key, r in data["record"].items():
        require(
            r["saved_sha256"] == stock.BASES[key]["saved_sha256"]
            and r["resistor"] == stock.BASES[key]["patch"]["resistor"]
            and r["pads"] == assembly.expected(key),
            "board_identity",
        )
        boards[key] = assessment.branch(
            key, *assignment[key], r["pads"], values=r["values"], crosscheck=True
        )
        require(boards[key]["values"] == r["values"], "missing_values")
    return assessment.verdict(assignment, boards)


def run(sessions, demos, out):
    data = closed(sessions)
    core._fresh(out, (sessions, demos))
    out.mkdir(parents=True)
    versions = engines()
    records = {}
    prepared = None
    for key, names in exercise.DRAFTS.items():
        (out / key).mkdir()
        if key == "K01":
            prepared = lots.prepare(demos, out / "original")
        for name in names:
            item = f"{key}/{name}"
            start = monotonic()
            print("Checking", item, flush=True)
            result = (
                supply(sessions / item, out / item)
                if key == "P01"
                else replacement(sessions / item, out / item, demos, prepared)
            )
            records[item] = dict(data=result, native_seconds=round(monotonic() - start, 3))
            core._write_record(out / key / (name + ".json"), records[item])
    require(closed(sessions) == data, "changed_closure")
    root = dict(closure=digest(canonical(data)), engines=versions, records=records)
    core._write_record(out / "measurements.json", root)
    return root
