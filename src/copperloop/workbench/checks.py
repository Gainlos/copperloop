"""Fresh physical checks on a validated copy of a public T00 delivery.

The receipt is replayable evidence, not an authorization token. It never
substitutes for independent grading or checks AC performance.
"""

from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from ..assembly.schematic import _uuid, write_libraries
from ..blind import kit
from ..blind.workorder import DEV, canonical, digest, parse
from ..board import kicad
from ..design.contract import MAX_BYTES
from ..functional.fixture import _id

PROTOCOL = "copperloop-t00-preflight-1"
SAVED = "saved.kicad_pcb"
RECEIPT = "receipt.json"
EVIDENCE = {SAVED, "erc.json", "drc.json", RECEIPT}
FIXES = {
    "shorting_items": "Reroute the segment away from the other net. Plated pads occupy both layers.",
    "clearance": "Move the indicated copper farther apart on the design grid.",
    "unconnected_items": "Connect the indicated pads or segments. Change layers only at a plated pad.",
    "solder_mask_bridge": "Keep other nets clear of the exposed pad.",
    "track_dangling": "Remove or reconnect the free segment end.",
    "erc": "Check pin assignments and net names in design.json.",
    "parity": "Check the netlist and regenerate schematic and PCB together.",
    "drc": "Inspect the listed board objects and reroute the affected tracks.",
}


def _read(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"Expected a regular unlinked file: {path.name}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Oversized file: {path.name}")
    return data


def _directory(folder, names):
    if (
        folder.is_symlink()
        or not folder.is_dir()
        or {p.name for p in folder.iterdir()} != set(names)
    ):
        raise ValueError(f"Expected a directory containing exactly {', '.join(sorted(names))}")


def _hashes(files):
    return {name: digest(data) for name, data in files.items()}


def _snapshot(delivery, kit_dir):
    # The public starter design is editable. Never execute code from a supplied kit.
    public = kit.bundle(DEV)
    if kit_dir is not None:
        if kit_dir.is_symlink() or not kit_dir.is_dir():
            raise ValueError("Expected a public T00 kit directory")
        for name, data in public.items():
            if name != "design.json" and _read(kit_dir / name, len(data)) != data:
                raise ValueError(f"Public T00 kit mismatch: {name}")
    _directory(delivery, kit.FILES)
    raw = _read(delivery / "design.json", MAX_BYTES)
    expected = kit.artifacts(DEV["id"], raw)
    for name, data in expected.items():
        if name != "design.json" and _read(delivery / name, 256 * 1024) != data:
            raise ValueError(f"{name} differs from source. Regenerate all files with T00 cad.py.")
    return expected, digest(canonical(_hashes(public)))


def _source_objects(raw):
    """Resolve KiCad UUIDs to editable zero-based track indexes and component pins."""
    design = parse(raw)
    objects = {}
    for ref, nets in (kit.PORTS | design["netlist"]).items():
        objects[_uuid(ref)] = ref
        for pin, net in enumerate(nets, 1):
            key = _id(f"{ref}/{pin}").split('"')[1]
            objects[key] = f"{ref}.{pin} [{net}]"
    for i, track in enumerate(design["tracks"]):
        for j in range(len(track["points"]) - 1):
            key = _id(f"track/{i}/{j}").split('"')[1]
            objects[key] = f"tracks[{i}] segment {j} [{track['net']}] {track['layer']}"
    return objects


def _report(raw, source, version, objects):
    """Keep technical fields. Discard run dates, translated text and unstable ordering."""
    report = parse(raw)
    if (
        not isinstance(report, dict)
        or report.get("source") != source
        or report.get("kicad_version") != version
        or report.get("coordinate_units") != "mm"
        or sorted(report.get("included_severities", [])) != ["error", "exclusion", "warning"]
    ):
        raise ValueError(f"Incomplete or mismatched KiCad report for {source}")

    def rows(group, name):
        if not isinstance(group, dict) or not isinstance(group.get(name), list):
            raise ValueError(f"Missing KiCad section {name}")
        return group[name]

    def normalize(issue):
        items = []
        for item in rows(issue, "items"):
            uuid = item["uuid"]
            items.append(dict(uuid=uuid, object=objects.get(uuid), mm=item["pos"]))
        return dict(
            type=issue["type"], severity=issue["severity"], items=sorted(items, key=canonical)
        )

    try:
        if source == kit.SCH:
            sheets = rows(report, "sheets")
            if not sheets:
                raise ValueError("Empty KiCad ERC report")
            stages = {"erc": [v for sheet in sheets for v in rows(sheet, "violations")]}
        else:
            stages = {
                "drc": rows(report, "violations"),
                "connectivity": rows(report, "unconnected_items"),
                "parity": rows(report, "schematic_parity"),
            }
        return {
            "source": source,
            "kicad_version": version,
            "ignored_checks": sorted(row["key"] for row in rows(report, "ignored_checks")),
            "stages": {
                stage: sorted(map(normalize, issues), key=canonical)
                for stage, issues in stages.items()
            },
        }
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Malformed KiCad report for {source}") from exc


def _feedback(stages):
    grouped = defaultdict(list)
    for stage, issues in stages.items():
        for issue in issues:
            grouped[stage, issue["type"]].append(issue)
    return [
        {
            "stage": stage,
            "code": code,
            "count": len(rows),
            "example": [item["object"] or item["mm"] for item in rows[0]["items"][:2]],
            "fix": FIXES.get(code, FIXES.get(stage, FIXES["drc"])),
        }
        for (stage, code), rows in sorted(grouped.items())
    ]


def _execute(delivery, kit_dir):
    files, public_sha = _snapshot(delivery, kit_dir)
    with TemporaryDirectory(prefix="copperloop-t00-") as tmp:
        work = Path(tmp) / "project"
        kit.write(work, files)
        write_libraries(files[kit.PCB], work)
        version = kicad("version", cwd=work)
        if not version.startswith("10."):
            raise RuntimeError(f"Expected KiCad 10.x, found {version}")
        flags = ("--format", "json", "--severity-all", "-o")
        kicad("sch", "erc", *flags, "erc.json", kit.SCH, cwd=work)
        kicad(
            "pcb",
            "drc",
            "--refill-zones",
            "--save-board",
            "--schematic-parity",
            *flags,
            "drc.json",
            kit.PCB,
            cwd=work,
        )
        objects = _source_objects(files["design.json"])
        reports = {
            name: _report((work / name).read_bytes(), source, version, objects)
            for name, source in (("erc.json", kit.SCH), ("drc.json", kit.PCB))
        }
        evidence = {name: canonical(data) for name, data in reports.items()}
        evidence[SAVED] = (work / kit.PCB).read_bytes()
    stages = reports["erc.json"]["stages"] | reports["drc.json"]["stages"]
    issues = _feedback(stages)
    binding = dict(
        protocol=PROTOCOL,
        task=DEV["id"],
        public_kit_sha256=public_sha,
        files_sha256=_hashes(files),
        kicad_version=version,
    )
    receipt = {
        "binding": binding,
        "binding_sha256": digest(canonical(binding)),
        "evidence_sha256": _hashes(evidence),
        "status": "issues" if issues else "clean",
        "checks": {stage: len(rows) for stage, rows in stages.items()},
        "issues": issues,
        "scope": "T00 source, BOM, ERC, DRC, connectivity and parity only. No AC or final grade.",
    }
    evidence[RECEIPT] = canonical(receipt)
    return receipt, evidence


def preflight(delivery: Path, out: Path, *, kit_dir: Path | None = None):
    """Write a new evidence directory. Leave the input delivery untouched."""
    if (
        out.exists()
        or out.is_symlink()
        or any(
            out.resolve().is_relative_to(folder.resolve())
            for folder in (delivery, kit_dir)
            if folder is not None
        )
    ):
        raise ValueError("Choose a fresh output directory outside the delivery and kit")
    receipt, evidence = _execute(delivery, kit_dir)
    kit.write(out, evidence)
    return receipt


def verify(delivery: Path, run: Path, *, kit_dir: Path | None = None):
    """Rebuild and replay every check. Never trust a recorded status or digest."""
    _directory(run, EVIDENCE)
    receipt, expected = _execute(delivery, kit_dir)
    for name, data in expected.items():
        if _read(run / name, len(data) + 1) != data:
            raise ValueError(f"Stale or altered preflight evidence: {name}. Run preflight again.")
    return receipt
