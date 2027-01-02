"""One preserved upstream project and its local C5 change order. No source redistribution."""

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path

from ..blind.workorder import digest, parse
from ..engineering import review
from ..intake import fetch
from ..pool import catalog, runner, study
from ..revision import core
from ..suite.pack import require

ID = "SNS07"
UPSTREAM = "sametgokmen/ppg-pulse-sensor"
COMMIT = "10972f26e397df76ddcf0cfcb2ffcd6cd7496e81"
CIRCUIT = "c6fe9aeb659d4b48045d07349697d95e16c596a673da6e42009e7d69a420e774"
LAND = "Capacitor_SMD:C_0805_2012Metric"
BASE = "4.7u"
BOM = "change-order.csv"
HEAD = ("reference", "value", "footprint", "manufacturer", "part_number", "quantity")
VALUE = re.compile(rb'(\(property "Value" ")((?:[0-9]+\.)?[0-9]+u)(")')


@dataclass(frozen=True)
class Project:
    paths: dict
    snapshot: dict
    recorded: dict

    def source(self):
        return review.fingerprint(self.snapshot)

    def writable(self):
        return {self.paths["pcb"], self.paths["schematic"]}


def original(parent, cache):
    cohort = parent / "v39"
    runner.pinned(cohort)
    require(digest((cohort / "results.lock").read_bytes()) == runner.RESULTS, "uncertified_results")
    summary = study.verify(cohort)
    (admission,) = [r for r in summary["records"] if r["id"] == ID]
    require(
        admission["split"] == "dev"
        and admission["status"] == "structural"
        and admission["repeat"]
        and not admission["blockers"],
        "not_development",
    )
    ((row, source),) = [(r, s) for r, s in study.roster(cohort) if r["id"] == ID]
    require(
        row["split"] == "dev" and row["commit"] == COMMIT and row["repo"] == UPSTREAM,
        "unexpected_project",
    )
    catalog.verify_cache(row, source, cache)
    recorded = next(
        r for r in parse((cohort / "measurements-1.json").read_bytes())["rows"] if r["id"] == ID
    )
    require(recorded["structure"]["circuit_sha256"] == CIRCUIT, "unexpected_circuit")
    snapshot = {}
    for item in source["files"]:
        rel = item["path"]
        raw = (cache / ID / rel).read_bytes()
        fetch._verify(raw, item)
        snapshot[rel] = raw
    return Project({k: row[k] for k in ("pcb", "schematic", "project")}, snapshot, recorded)


def order(item):
    fields = ("C5", item["value"], LAND, item["manufacturer"], item["mpn"], "1")
    require(
        all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._: -]{0,100}", s) for s in fields), "invalid_order"
    )
    stream = io.StringIO()
    csv.writer(stream, lineterminator="\n").writerows((HEAD, fields))
    return stream.getvalue().encode("ascii")


def read_order(raw, items):
    """The item code alone cannot override the measured part value."""
    matches = [key for key, item in items.items() if raw == order(item)]
    require(len(matches) == 1, "invalid_change_order")
    return matches[0]


def substitute(raw, value):
    require(re.fullmatch(r"(?:[0-9]+\.)?[0-9]+u", value) and len(value) < 12, "invalid_value")
    marker = b'(property "Value" "4.7u"'
    require(raw.count(marker) == 1, "ambiguous_value")
    return raw.replace(marker, b'(property "Value" "' + value.encode() + b'"', 1)


def propose(project, item):
    result = project.snapshot.copy()
    for rel in project.writable():
        result[rel] = substitute(result[rel], item["value"])
    result[BOM] = order(item)
    return result


def read_change(original, candidate):
    """Independently locate one scalar difference, rejecting all other byte edits."""
    matches = [m for m in VALUE.finditer(original) if m.group(2) == b"4.7u"]
    require(len(matches) == 1, "invalid_baseline")
    a, b = matches[0].span(2)
    length = len(candidate) - (len(original) - (b - a))
    require(
        1 <= length <= 11
        and original[:a] == candidate[:a]
        and original[b:] == candidate[a + length :],
        "outside_c5",
    )
    raw = candidate[a : a + length]
    require(re.fullmatch(rb"(?:[0-9]+\.)?[0-9]+u", raw), "invalid_scalar")
    return raw.decode("ascii")


def inspect(project, raw, items):
    require(set(raw) == project.snapshot.keys() | {BOM}, "unexpected_files")
    for name, data in project.snapshot.items():
        if name not in project.writable():
            require(raw[name] == data, "protected_file")
    values = [read_change(project.snapshot[path], raw[path]) for path in sorted(project.writable())]
    require(len(set(values)) == 1, "cad_disagreement")
    part = read_order(raw[BOM], items)
    require(values[0] == items[part]["value"], "order_disagreement")
    return dict(
        source=project.source(),
        submitted=review.fingerprint(raw),
        part=part,
        value=values[0],
        changed=sorted(k for k in project.snapshot if raw[k] != project.snapshot[k]),
        bom=digest(raw[BOM]),
    )


def export(project, item, out: Path):
    core._fresh(out, ())
    snapshot = propose(project, item)
    core._write_snapshot(out, snapshot)
    require(review.files(out) == snapshot, "export_drift")
    return dict(submitted=review.fingerprint(snapshot), source=project.source())
