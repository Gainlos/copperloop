"""Fresh host-side acceptance of a sealed single- or dual-station C7 delivery."""

import json
import re

from copperloop.comparator import archive, review, study
from copperloop.dispatch import contract, package
from copperloop.dispatch import study as dispatch

_JOB = ",".join(sorted(contract.STATIONS))
_DECIDED = ("pass", "functional_failure")


def _unresolved(pin, issue):
    # Never retain exception text, process logs or unverified record fragments.
    return dict(job=_JOB, submitted=pin, status="unresolved", issue=issue)


def _grade_one(pin, project, image):
    """Run the project once for both loads, retaining only verified native evidence."""
    try:
        raw = study.evaluate(_JOB, project.copy(), image)
    except Exception:
        return _unresolved(pin, "evaluation_error")
    try:
        record = json.loads(json.dumps(raw, allow_nan=False))
        if record["job"] != _JOB or record["submitted"] != pin:
            raise ValueError("project_binding")
        review.grade(_JOB, project.copy(), record)
        if record["status"] != "measured":
            return _unresolved(pin, "native_unresolved")
        if record["responses"].keys() != set(contract.STATIONS):
            raise ValueError("load_coverage")
        for tag in contract.STATIONS:
            state = archive.status(record, [tag])
            if state == "unresolved":
                return _unresolved(pin, "load_unresolved")
            if state not in _DECIDED or state != record["responses"][tag]["status"]:
                raise ValueError("load_verdict")
        return record
    except Exception:
        return _unresolved(pin, "verification_error")


def _snapshot(files):
    if type(files) is not dict or any(
        type(k) is not str or type(v) is not bytes for k, v in files.items()
    ):
        raise ValueError("file_types")
    return files.copy()


def _selected(variants, snapshot):
    if package.emit(variants) != snapshot:
        raise ValueError("delivery_binding")
    tags = tuple(row["station"] for row in variants)
    if tags not in (("left",), ("eco",), contract.STATIONS):
        raise ValueError("station_order")
    return tags


def _unpack(variants, snapshot):
    # unpack independently reads both actual BOMs and compares the entire rebuilt
    # bundle. emit also enforces exact input types (in particular bool vs int).
    tags = _selected(variants, snapshot)
    links, projects = dispatch.unpack(snapshot)
    if tuple(links) != tags or set(links.values()) != set(projects):
        raise ValueError("project_coverage")
    parts = json.loads(snapshot[package.INDEX])["assemblies"]
    labels = {p["station"]: p["part_number"] for p in parts}
    if tuple(labels) != tags or len(set(labels.values())) != len(tags):
        raise ValueError("assembly_numbers")
    return links, projects, labels


def grade(variants: list, files: dict[str, bytes], image: str) -> dict:
    """Check submitted bytes and run fresh native validation. Never authorize export here."""
    valid_image = type(image) is str and re.fullmatch(r"sha256:[0-9a-f]{64}", image)
    result = dict(
        eligible=False,
        package_sha256=None,
        image=image if valid_image else None,
        stations={},
        records={},
    )
    try:
        snapshot = _snapshot(files)
        result["package_sha256"] = review.fingerprint(snapshot)
        if not valid_image:
            return dict(result, issue="image_id")
        links, projects, labels = _unpack(variants, snapshot)
    except Exception:
        return dict(result, issue="invalid_package")

    records = result["records"]
    stations = result["stations"]
    for pin, project in sorted(projects.items()):
        records[pin] = _grade_one(pin, project, image)
    for tag, pin in links.items():
        other = next(name for name in contract.STATIONS if name != tag)
        record = records[pin]
        checks = record.get("responses", {})
        stations[tag] = dict(
            submitted=pin,
            part_number=labels[tag],
            status=checks[tag]["status"] if checks else "unresolved",
            swapped=checks[other]["status"] if checks else "unresolved",
        )
    # A changed input while the native engine was running must not inherit this verdict.
    try:
        if _snapshot(files) != snapshot or _selected(variants, snapshot) != tuple(links):
            return dict(result, issue="input_changed")
    except Exception:
        return dict(result, issue="input_changed")
    if any(r["status"] != "measured" for r in records.values()):
        return dict(result, issue="unresolved")
    if any(r["status"] != "pass" for r in stations.values()):
        return dict(result, issue="station_failure")
    result["eligible"] = True
    return result
