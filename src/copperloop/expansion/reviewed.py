"""Optional high-precision grading of one new saved P01 submission."""

from hashlib import sha256

from ..comparison.plan import read
from ..design.grade import hashes
from ..functional import spice
from ..functional.calibration import TARGET
from ..functional.fixture import InvalidArtifact
from ..functional.grade import write_json
from ..suite.pack import digest, require
from . import audit, grade, physical, precision, spec

PROTOCOL = "copperloop-reviewed-supply-1"


def refine(record, identity, prior=None):
    """Use a byte-bound patch as the case ID, never a catalogue index."""
    row = dict(id=identity, **record)
    points = []
    unstable = []
    updates = []
    values = list(record["values"])
    if values:
        for i, (item, value) in enumerate(zip(precision.target_cases(), values, strict=True)):
            if not precision.near(item[-1], value):
                continue
            if prior is not None:
                require(len(prior) > len(points), "Missing waveform evidence")
            source = prior[len(points)] if prior is not None else None
            if prior is not None:
                require(isinstance(source, dict), "Bad recorded probe")
            sample, raw, stable, changed = precision.replay(row, *item, i, source)
            points.append(sample)
            if not stable:
                unstable.append(i)
            elif changed:
                updates.append(dict(index=i, original=value, reviewed=raw))
            values[i] = raw
    if prior is not None:
        require(digest(prior) == digest(points), "Extra waveform evidence")
    result = grade.result(record["board"], values)
    if unstable:
        result.update(status="verification_conflict", passed=None)
    return dict(**result, probes=points, unstable=unstable, changes=updates)


def report(out, patch, identity, saved=None):
    evidence = out / "evidence"
    first = read(evidence / "grade.json")
    require(first["submitted_sha256"] == identity, "Different submitted file")
    initial = dict(
        protocol=PROTOCOL,
        task=spec.KEY,
        engines=TARGET,
        submitted_sha256=identity,
        first_status=first["status"],
        initial_sha256=digest(first),
        review_policy=precision.PROTOCOL,
    )
    if first["status"] == "runtime_error":
        return dict(**initial, status="runtime_error", passed=None, reason="initial_engine_failure")
    before = physical.original(evidence / "before", replay=True)
    record = audit.intake(out, patch, before)
    prior = None if saved is None else saved["probes"]
    # Never let missing recorded samples switch an offline check into simulator mode.
    require(saved is None or isinstance(prior, list), "Recorded probes required")
    return dict(**initial, **refine(record, identity, prior))


def evaluate(source, out):
    out.mkdir(exist_ok=False, parents=True)
    result = dict(protocol=PROTOCOL, task=spec.KEY, passed=None, status="runtime_error")
    try:
        patch, identity = physical.read_patch(source)
        # Preserve only a validated, bounded submission. Recheck bytes after the copy.
        with source.open("rb") as stream:
            raw = stream.read(32769)
        require(len(raw) <= 32768 and sha256(raw).hexdigest() == identity, "Changed patch")
        path = out / "patch.json"
        path.write_bytes(raw)
        grade.evaluate(path, out / "evidence")
        result = report(out, patch, identity)
    except InvalidArtifact as exc:
        result.update(status="invalid_artifact", reason=str(exc), passed=False)
    except (spice.SimulatorError, OSError, ValueError, RuntimeError, ArithmeticError) as exc:
        result["reason"] = type(exc).__name__
    result["artifacts"] = hashes(out)
    write_json(out / "grade.json", result)
    return result


def check(out):
    """Verify an offline review with complete local native artifacts, without rerunning engines."""
    saved = read(out / "grade.json")
    require(type(saved.get("passed")) in (bool, type(None)), "Invalid recorded verdict")
    require(hashes(out) == saved["artifacts"], "Changed review artifacts")
    patch, identity = physical.read_patch(out / "patch.json")
    expected = report(out, patch, identity, saved)
    require(expected["status"] != "runtime_error", "No completed numerical review")
    audit.verify_grade(saved, expected)
    require(saved.keys() == expected.keys() | {"artifacts"}, "Unknown review evidence")
    return saved
