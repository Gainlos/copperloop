"""Declare the hidden fields that KiCad would otherwise create with random IDs."""

from ..blind.workorder import digest
from ..engineering.review import fingerprint
from . import board, exporter
from .contract import JOBS, need, parts, uid, validate


def metadata(pcb, job, channels):
    """Change the generated instances only. Match whole footprints, never project text."""
    sources = JOBS[job]
    layout = board.geometry(sources, channels)
    for part in parts(sources, channels):
        ref = part["ref"]
        origin = layout["placements"][ref]
        instance = board._module(part["footprint"].split(":")[1], part, origin).encode()
        need(pcb.count(instance) == 1, "instance_scope")
        props = "".join(
            f'(property "{field}" "" (at 0 0 {origin[2]}) (layer "F.Fab") (hide yes) '
            f'(uuid "{uid("footprint", ref, field)}") (effects (font (size 1.27 1.27))))\n'
            for field in ("Datasheet", "Description")
        ).encode()
        pcb = pcb.replace(instance, instance.replace(b"(attr ", props + b"(attr ", 1))
    return pcb


def compile_files(base, job, channels):
    files = exporter.compile_files(base, job, channels)
    pcb = base.paths["pcb"]
    files[pcb] = metadata(files[pcb], job, channels)
    return files


def verify(base, job, files):
    if base.snapshot == files:
        raise ValueError("unchanged")
    need(exporter.DESIGN in files, "missing_design")
    channels = exporter.decode(files[exporter.DESIGN], job)
    rebuilt = compile_files(base, job, channels)
    need(files.keys() == rebuilt.keys(), "file_scope")
    need(files[exporter.BOM] == rebuilt[exporter.BOM], "bill_mismatch")
    need(files[base.paths["project"]] == base.snapshot[base.paths["project"]], "rule_change")
    need(rebuilt == files, "unaccounted_edits")
    return dict(
        job=job,
        source=base.source(),
        submitted=fingerprint(files),
        plan=digest(files[exporter.DESIGN]),
        bom=digest(files[exporter.BOM]),
        size=validate(job, channels),
    )
