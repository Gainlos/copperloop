"""Participant-side review for two public, fixed development projects."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from ..assembly.verify import PCB
from ..blind.workorder import canonical, digest, parse
from ..board import kicad, read_board
from ..design import physical as native
from ..expansion import physical as project
from ..replacement import assembly
from ..revision import core
from . import led, rail, writer

# Commitments to pristine participant exports. No private evaluator records.
EXPORTS = {
    "K01": "e1c9e656f2164e609fc1a4d6a7558f507ffbf4aadd05361894d8558e7d671bc5",
    "P01": "fc8550041b6e95a5bff80c57b848f061321636e68d80b24b0c193592e3c6eb1f",
}
SUBMISSION = {"P01": {"patch.json"}, "K01": set(assembly.FILES)}
POLICY = "public-change-1"


def files(folder, *, limit=24 * 1024 * 1024):
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("expected_directory")
    data = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("linked_artifact")
        if path.is_dir():
            continue
        if not path.is_file() or path.stat().st_nlink != 1 or len(data) >= 150:
            raise ValueError("invalid_artifact")
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        limit -= len(raw)
        if limit < 0:
            raise ValueError("size_limit")
        data[path.relative_to(folder).as_posix()] = raw
    return data


def fingerprint(snapshot):
    return digest(canonical(core._index(snapshot)))


def kit(folder):
    initial = files(folder)
    key = next((k for k, v in EXPORTS.items() if fingerprint(initial) == v), None)
    if not key:
        raise ValueError("expected_pristine_engineering_export")
    return key, initial, parse(initial["requirements.json"])


def patch(key, path, initial):
    material = files(path)
    if material == initial:
        return {name: initial[name] for name in SUBMISSION[key]}
    if set(material) != SUBMISSION[key]:
        raise ValueError("changes_outside_order")
    return material


def propose(folder, out):
    key, initial, req = kit(folder)
    core._fresh(out, (folder,))
    if key == "P01":
        result = rail.route(req, *rail.choose(req))
        raw = canonical(result)
        project.parse(raw)
        proposed = {"patch.json": raw}
    else:
        with TemporaryDirectory() as tmp:
            loc = Path(tmp)
            assembly.write(loc, led.propose(folder))
            proposed = files(loc)
    if initial != files(folder):
        raise ValueError("changed_kit")
    core._write_snapshot(out, proposed)
    return dict(task=key, submission=fingerprint(proposed), method="deterministic_public_search")


def _fixed(before, after):
    return (
        before["rules"] == after["rules"]
        and Counter(before["objects"]) <= Counter(after["objects"])
        and before["pins"].items() <= after["pins"].items()
        and before["values"].items() <= after["values"].items()
    )


def _power(req, raw, root, name, baseline):
    p = project.parse(raw["patch.json"])
    loc = root / name
    loc.mkdir()
    writer.create(req, p, loc)
    output = {"project/" + k: v for k, v in files(loc).items()} | raw
    native.execute(loc)
    after = project.identify(loc)
    reported = native.reports(loc)
    checks = {k: not v for k, v in reported.items()}
    checks["preserved"] = _fixed(baseline, after)
    layout = writer.merge(req, p)
    checks.update(writer.match(loc, layout, after))
    geometry = native._geometry(read_board(loc / PCB), layout)
    checks.update({k: bool(geometry[k]) for k in ("outline", "placement", "copper")})
    checks["mechanical"] = not geometry["mechanical"]
    added = round(geometry["trace_mm"] - baseline["length"], 6)
    checks["length"] = 0 <= added <= 80
    if p and not all(checks.values()):
        result = dict(
            status="issues", issues=[], requirements=[], electrical_scope="blocked_by_project"
        )
    else:
        result = rail.check(req, p)
        result["electrical_scope"] = "public_estimate" if p else "missing_addition"
        if p:
            refined = rail.check(req, p, steps=16)
            checks["stable_windows"] = [item["outside"] for item in result["requirements"]] == [
                item["outside"] for item in refined["requirements"]
            ]
    if not all(checks.values()):
        result["status"] = "issues"
        result["issues"].extend(k for k, v in checks.items() if not v)
    result.update(
        checks=checks,
        reports=reported,
        added_mm=added,
        saved_sha256=digest((loc / PCB).read_bytes()),
    )
    return output, result, p


def _rail_review(req, original, candidate, root):
    loc = root / "base"
    loc.mkdir()
    writer.create(req, {}, loc)
    version = kicad("version", cwd=loc)
    if not version.startswith("10."):
        raise ValueError("requires_kicad_10")
    native.execute(loc)
    base = project.identify(loc)
    base["length"] = native._geometry(read_board(loc / PCB), req["existing"])["trace_mm"]
    left, before, a = _power(req, original, root, "first", base)
    right, after, b = _power(req, candidate, root, "proposal", base)
    changes = {
        key: dict(before=a.get(key), after=b.get(key))
        for key in sorted(a.keys() | b.keys())
        if a.get(key) != b.get(key)
    }
    context = dict(
        kicad=version,
        original_board=project.signature(base),
        time_steps_us=[0.125, 0.0625],
        corner_order=rail.REFS,
        limit_mm=80,
    )
    return left, right, before, after, changes, context


def _led_review(folder, initial, original, candidate, root):
    def inspect(snapshot, name):
        location = root / name
        core._write_snapshot(location, snapshot)
        assignment, _ = assembly.read(location)
        return assignment, led.check(folder, assignment)

    a, before = inspect(original, "first")
    b, after = inspect(candidate, "proposal")
    changes = {k: dict(before=a[k], after=b[k]) for k in a if a[k] != b[k]}
    shared = {k: v for k, v in initial.items() if "/" in k}
    return (
        shared | original,
        shared | candidate,
        before,
        after,
        changes,
        dict(
            preserved_project_files=len(shared),
            projects_sha256=fingerprint(shared),
            reference="D910",
        ),
    )


def review(folder, first, proposal):
    key, initial, req = kit(folder)
    original = patch(key, first, initial)
    candidate = patch(key, proposal, initial)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        if key == "P01":
            record = _rail_review(req, original, candidate, root)
        else:
            record = _led_review(folder, initial, original, candidate, root)
    left, right, before, after, changes, context = record
    if (
        initial != files(folder)
        or original != patch(key, first, initial)
        or candidate != patch(key, proposal, initial)
    ):
        raise ValueError("inputs_changed_during_review")
    context.update(
        kit_sha256=EXPORTS[key],
        requirements_sha256=digest(initial["requirements.json"]),
        implementation={
            p.name: digest(p.read_bytes())
            for p in map(
                Path, (__file__, rail.__file__, led.__file__, writer.__file__, core.__file__)
            )
        },
    )
    return core.Review(
        key,
        POLICY,
        left,
        right,
        context,
        before,
        after,
        changes,
        () if changes else ("no_engineering_change",),
        (folder, first, proposal),
    )
