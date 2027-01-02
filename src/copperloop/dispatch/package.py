"""Deterministic, station-bound bundles for the editable C7 comparator projects.

A bundle is a map of relative names to bytes. Inspection derives the candidate
from the local BOM before comparing every byte to a fresh rendering. The caller
must independently pin the complete submission to distinguish a wholesale
replacement by another valid bundle.
"""

import hashlib
import json
import re

from copperloop.comparator import assembly, orders

STATIONS = orders.ORDERS["C7"]
INDEX = "index.json"
DIFFERENCES = "differences.csv"
_HEADER = "reference,value,footprint,quantity,populate"
_RESISTORS = ("R1", "R2", "R3", "R4")


def _json(record: dict) -> bytes:
    return (
        json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode("ascii")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ordered(variants: list[dict]) -> dict:
    if type(variants) is not list or not 1 <= len(variants) <= len(STATIONS):
        raise ValueError("variant_count")
    by_station = {}
    for row in variants:
        if type(row) is not dict or row.keys() != {"station", "design"}:
            raise ValueError("variant_fields")
        station, design = row["station"], row["design"]
        if type(station) is not str or station not in STATIONS or station in by_station:
            raise ValueError("variant_station")
        assembly.validate(design)
        if design[0] != orders.TARGET:
            raise ValueError("variant_comparator")
        by_station[station] = design
    return {s: by_station[s] for s in STATIONS if s in by_station}


def _differences(parts: list[dict], designs: dict) -> bytes:
    # The column headings keep each cut sheet bound to the corresponding assembly.
    headers = [f"{p['station']} ({p['part_number']})" for p in parts]
    lines = [",".join(["reference", *headers])]
    for i, reference in enumerate(_RESISTORS, 1):
        values = [f"{d[i]}k" if d[i] else "ABSENT" for d in designs.values()]
        if len(set(values)) > 1:
            lines.append(",".join([reference, *values]))
    return ("\n".join(lines) + "\n").encode("ascii")


def emit(variants: list[dict]) -> dict[str, bytes]:
    """Return one isolated native project per selected station in canonical order."""
    designs = _ordered(variants)
    result, parts = {}, []
    for station, design in designs.items():
        project = assembly.emit(design)
        hashes = {name: _sha(data) for name, data in project.items()}
        fingerprint = _sha(_json(hashes))
        identity = dict(
            station=station,
            part_number=f"CL-C7-{station.upper()}-{fingerprint[:16].upper()}",
            project_sha256=fingerprint,
        )
        ticket = _json(identity)
        result[f"{station}/identity.json"] = ticket
        result.update({f"{station}/project/{name}": data for name, data in project.items()})
        parts.append(dict(**identity, identity_sha256=_sha(ticket), files_sha256=hashes))
    delta = _differences(parts, designs)
    result[DIFFERENCES] = delta
    result[INDEX] = _json(dict(version=1, assemblies=parts, differences_sha256=_sha(delta)))
    return result


def _read_bom(raw: bytes) -> list:
    # The native BOM is deliberately a tiny, unquoted ASCII subset of CSV.
    if len(raw) > 1024:
        raise ValueError("bom_size")
    lines = raw.decode("ascii").splitlines()
    if len(lines) not in (7, 8) or lines[0] != _HEADER:
        raise ValueError("bom_layout")
    values = {}
    for line in lines[1:]:
        ref, value, footprint, quantity, populate = line.split(",")
        if ref in values or (quantity, populate) != ("1", "yes") or not footprint:
            raise ValueError("bom_row")
        values[ref] = value
    required = {"C1", "J1", "U1", "R1", "R2", "R3"}
    if values.keys() not in (required, required | {"R4"}) or values["U1"] != orders.TARGET:
        raise ValueError("bom_components")
    design = [values["U1"]]
    for ref in _RESISTORS:
        if ref not in values:
            design.append(0)
            continue
        text = values[ref]
        if not re.fullmatch(r"[1-9][0-9]{0,2}(?:\.[1-9])?k", text):
            raise ValueError("bom_resistance")
        design.append(float(text[:-1]) if "." in text else int(text[:-1]))
    return design


def inspect(files: dict[str, bytes]) -> list[dict]:
    """Recover the installed designs without trusting any index, label or digest."""
    if type(files) is not dict or any(
        type(k) is not str or type(v) is not bytes for k, v in files.items()
    ):
        raise ValueError("bundle_format")
    variants = []
    for station in STATIONS:
        bom = f"{station}/project/{assembly.BOM}"
        if bom in files:
            variants.append(dict(station=station, design=_read_bom(files[bom])))
    # This also checks the native part grid and the exact set of permitted paths.
    # Do not deserialize the untrusted index or open paths supplied in the map.
    if files != emit(variants):
        raise ValueError("bundle_mismatch")
    return variants
