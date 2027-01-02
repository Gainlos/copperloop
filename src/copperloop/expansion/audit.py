"""Recompute the coupled-supply experiment from native artifacts or compressed readings."""

import gzip
import json
import math
import re
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

from ..assembly.verify import SCH
from ..design.grade import hashes
from ..functional.calibration import TARGET
from ..functional.grade import write_json
from ..suite.audit import read
from ..suite.pack import digest, require
from . import bench, grade, model, physical, spec, study

MAX_ARCHIVE = 64 * 1024 * 1024
EVIDENCE = "readings.json.gz"


def verify_grade(saved, expected):
    # The eigensolver depends on the local BLAS. Permit roundoff only in the
    # derived maximum model residual. The raw observations and every gate stay exact.
    if expected["electrical"]:
        current = expected["electrical"]["max_error"]
        original = saved["electrical"]["max_error"]
        require(
            original.keys() == current.keys()
            and all(
                type(original[k]) in (int, float)
                and math.isclose(original[k], v, rel_tol=0, abs_tol=1e-11)
                and (original[k] <= bench.ERROR[k]) == (v <= bench.ERROR[k])
                for k, v in current.items()
            ),
            "residual",
        )
        # A conflicting measurement can itself include the predicted sample.
        # Compare the model float across BLAS builds, preserving every decision
        # and the actual native sample bit for bit, including equality at a gate.
        recorded = saved["electrical"].get("disagreements", [])
        for a, b in zip(recorded, expected["electrical"].get("disagreements", []), strict=True):
            old, new = a["predicted"], b["predicted"]
            lo, hi = b["low"], b["high"]
            require(
                type(old) in (float, int)
                and math.isclose(old, new, rel_tol=0, abs_tol=1e-11)
                and (lo <= old <= hi) == (lo <= new <= hi)
                and (abs(old - b["measured"]) <= bench.ERROR[b["signal"]])
                == (abs(new - b["measured"]) <= bench.ERROR[b["signal"]])
                and a == dict(b, predicted=old),
                "prediction",
            )
        electrical = dict(expected["electrical"], max_error=original)
        if "disagreements" in electrical:
            electrical["disagreements"] = recorded
        expected = dict(expected, electrical=electrical)
    require(all(saved[k] == v for k, v in expected.items()), "native_grade")


def intake(folder, proposal, before):
    evidence = folder / "evidence"
    if not (evidence / "grade.json").is_file():
        return dict(issue="missing")
    saved = read(evidence / "grade.json")
    require(
        saved["protocol"] == spec.PROTOCOL
        and saved["task"] == spec.KEY
        and saved["requirements_sha256"] == digest(spec.public()),
        "identity",
    )
    require(hashes(evidence) == saved["artifacts"], "artifacts")
    if saved["status"] == "runtime_error":
        return dict(issue="runtime_error", reason=saved.get("reason"))
    patch, identity = physical.read_patch(folder / "patch.json")
    require(
        patch == proposal and identity == saved["submitted_sha256"] and saved["engines"] == TARGET,
        "input",
    )
    project = evidence / "project"
    board = physical.inspect(patch, project, before)
    with TemporaryDirectory() as tmp:
        physical.create(patch, Path(tmp))
        require((project / SCH).read_bytes() == (Path(tmp) / SCH).read_bytes(), "schematic")
    if all(board["gates"].values()):
        values = bench.measure(evidence, board["devices"], replay=True)
    else:
        require(
            not list(evidence.glob("*.cir")) and not list(evidence.glob("*.log")),
            "unearned_simulation",
        )
        values = []
    expected = grade.result(board, values)
    verify_grade(saved, expected)
    return dict(board=board, values=values)


def point(key, patch, record):
    base = dict(id=key)
    if "issue" in record:
        require(
            record["issue"] in ("runtime_error", "archive_error", "missing"), "Unrecognized issue"
        )
        return dict(**base, status=record["issue"], passed=None, reason=record.get("reason"))
    board = record["board"]
    data = physical.design(patch)
    devices = {r: [value, *data["netlist"][r]] for r, value in data["bom"].items()}
    require(board["devices"] == devices, "readback")
    require(re.fullmatch("[0-9a-f]{64}", board["saved_sha256"]), "saved_identity")
    g = board["gates"]
    report = board["report"]
    require(
        g["added"] == bool(patch)
        and g["drc"] == (not (report["drc"] or report["opens"]))
        and g["parity"] == (not report["parity"])
        and g["erc"] == (not report["erc"]),
        "native_gates",
    )
    outcome = grade.result(board, record["values"])
    base.update(status=outcome["status"], passed=outcome["passed"], added_mm=board["added_mm"])
    if not outcome["electrical"]:
        return dict(**base, gates=g)
    behavior = outcome["electrical"]
    purchase = outcome["purchase"]
    return dict(
        **base,
        tap=devices["R3"][1],
        r=devices["R3"][0],
        c=devices["C3"][0],
        nominal=behavior["nominal"],
        gates=behavior["gates"],
        marginal=behavior["worst_margin"],
        max_error={k: round(v, 10) for k, v in behavior["max_error"].items()},
        unit_cents=purchase["cents"],
        shortage=purchase["shortage"],
        eligible=purchase["within_budget"] and not purchase["shortage"],
        probes=behavior["probes"],
        failed_points=behavior["failed_points"],
        disagreements=len(behavior["disagreements"]),
    )


def matches(row):
    key = row["id"]
    if row["passed"] is None:
        return False
    if key in ("joint", "alternate"):
        return row["passed"]
    if key == "unchanged":
        return row["status"] == "missing_feature" and row["gates"]["preserved"]
    if key == "gap":
        return row["status"] == "physical_failure" and not row["gates"]["drc"]
    if row["status"] != "electrical_failure":
        return False
    g = row["gates"]
    if key == "nominal":
        return (
            row["nominal"] and not g["startup"] and all(v for k, v in g.items() if k != "startup")
        )
    if key == "isolated":
        return g["addition"] and not g["existing"]
    if key in ("tap_out", "tap_a"):
        return not g["existing"]
    if key == "shortage":
        return row["shortage"] == {"4.7u": 50}
    return key == "fault" and not g["accessory_fault"]


def summarize(data, *, rows_out=None):
    census = data["census"]
    require(type(census) is bool, "kind")
    cases = study.population() if census else study.selected()
    require(data["plan"] == study.plan(cases, TARGET), "plan")
    rows = []
    readings = data["readings"]
    for (key, patch), record in zip(cases.items(), readings, strict=True):
        require(record["id"] == key, "pairing")
        if "issue" not in record:
            require(record["board"]["before_sha256"] == data["original"], "different_project")
        row = point(key, patch, record)
        if not census and row.get("probes"):
            tap, bom = grade.extract(record["board"])
            row["limiting"] = bench.score(tap, bom, record["values"])["limiting"]
        rows.append(row)
    if rows_out is not None:
        rows_out.extend(rows)
    measured = [r for r in rows if r.get("probes")]
    conflicts = sum(t["disagreements"] for t in measured)
    maxima = defaultdict(float)
    for r in measured:
        for k, v in r["max_error"].items():
            maxima[k] = max(maxima[k], v)
    result = dict(
        protocol=spec.PROTOCOL,
        engines=TARGET,
        case=spec.KEY,
        census=census,
        models=0,
        project_sha256=data["original"],
        plan_sha256=digest(data["plan"]),
        count=len(rows),
        measured=len(measured),
        status=dict(Counter(t["status"] for t in rows)),
        runtime_errors=sum(t["status"] == "runtime_error" for t in rows),
        unscored=sum(t["passed"] is None for t in rows),
        passes=sum(t["passed"] is True for t in rows),
        failed_tasks=sum(t["passed"] is False for t in rows),
        disagreements=conflicts,
        max_error=dict(maxima),
        probes=sum(t["probes"] for t in measured),
    )
    if census:
        predicted = model.enumerate_pairs()
        priority = []
        for estimate, r in zip(predicted, rows, strict=True):
            if not r.get("probes"):
                continue
            require(
                (estimate["tap"], estimate["resistor"], estimate["capacitor"])
                == (r["tap"], r["r"], r["c"]),
                "option",
            )
            if (
                estimate["available"] != r["eligible"]
                or (estimate["nominal"] >= 0) != r["nominal"]
                or ((estimate["worst"] >= 0) and estimate["available"]) != r["passed"]
            ):
                priority.append(r["id"])

        def count(seq):
            return dict(
                available=sum(r["eligible"] for r in seq),
                nominal=sum(r["eligible"] and r["nominal"] for r in seq),
                robust=sum(r["passed"] is True for r in seq),
                accessory_only=sum(r["eligible"] and r["gates"]["addition"] for r in seq),
                co_failures=sum(
                    r["gates"]["addition"] and not r["gates"]["existing"] and r["eligible"]
                    for r in seq
                ),
            )

        result.update(
            **count(measured),
            by_tap={tap: count([m for m in measured if m["tap"] == tap]) for tap in spec.TAPS},
            disagreements_by_case=priority,
            failures_by_gate=dict(
                Counter(k for r in measured for k, v in r["gates"].items() if not v)
            ),
            accepted=len(measured) == len(rows) and not priority and not conflicts,
            unmeasured=[r for r in rows if not r.get("probes")],
            passing_options=[
                {k: r[k] for k in ("id", "tap", "r", "c", "unit_cents", "marginal")}
                for r in measured
                if r["passed"]
            ],
            nominal_misses=[
                r["id"] for r in measured if r["eligible"] and r["nominal"] and r["passed"] is False
            ],
        )
    else:
        result.update(accepted=all(matches(t) for t in rows), trials=rows)
    return result


def audit(archive, out, *, census):
    require(not out.resolve().is_relative_to(archive.resolve()), "Choose a separate output")
    cases = study.population() if census else study.selected()
    plan = read(archive / "plan.json")
    require(plan == study.plan(cases, TARGET), "plan")
    before = physical.original(archive / "before", replay=True)
    readings = []
    for key, proposal in cases.items():
        try:
            result = intake(archive / key, proposal, before)
        except (
            OSError,
            ValueError,
            RuntimeError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            ParseError,
        ) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__
            )
            result = dict(issue="archive_error", reason=reason)
        readings.append(dict(id=key, **result))
    data = dict(plan=plan, original=physical.signature(before), census=census, readings=readings)
    result = summarize(data)
    out.mkdir(parents=True, exist_ok=False)
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    require(len(raw) <= MAX_ARCHIVE, "Evidence too large")
    (out / EVIDENCE).write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
    result["readings_sha256"] = sha256(raw).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    with gzip.open(archive / EVIDENCE, "rb") as stream:
        raw = stream.read(MAX_ARCHIVE + 1)
    require(len(raw) <= MAX_ARCHIVE, "Oversized archive")
    data = json.loads(raw)
    result = summarize(data)
    result["readings_sha256"] = sha256(raw).hexdigest()
    require(result == read(archive / "summary.json"), "Summary changed")
    return result
