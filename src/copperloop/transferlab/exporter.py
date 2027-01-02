"""Local append-only delivery format for two public tasks."""

from pathlib import Path

from ..blind.workorder import canonical
from . import board, schematic
from .contract import JOBS, need, parts, validate

DESIGN = "channels.json"
BOM = "monitor-bom.csv"


def table(old, kind):
    folder = "CopperLoop.pretty" if kind == "fp" else "CopperLoop.kicad_sym"
    need(b"CopperLoop" not in old, "library_collision")
    entry = f'(lib (name "CopperLoop") (type "KiCad") (uri "${{KIPRJMOD}}/{folder}") (options "") (descr ""))\n'.encode()
    if not old:
        return f"({kind}_lib_table (version 7)\n".encode() + entry + b")\n"
    end = old.rindex(b")")
    return old[:end] + entry + old[end:]


def order(job, channels):
    lines = ["reference,value,footprint,quantity,populate"]
    for d in parts(JOBS[job], channels):
        lines.append(
            ",".join(
                (
                    d["ref"],
                    d["value"],
                    d["footprint"],
                    "1",
                    "no" if d["ref"].startswith("TP") else "yes",
                )
            )
        )
    return ("\n".join(lines) + "\n").encode()


def compile_files(base, job, channels):
    validate(job, channels)
    files = base.snapshot.copy()
    origin = Path(base.paths["project"]).parent
    for kind in ("sym", "fp"):
        name = str(origin / f"{kind}-lib-table")
        files[name] = table(files.get(name, b""), kind)
    for key, raw in (board.libraries() | schematic.libraries()).items():
        name = str(origin / key)
        need(name not in files, "library_exists")
        files[name] = raw
    sch = base.paths["schematic"]
    pcb = base.paths["pcb"]
    files[sch] = schematic.add(files[sch], job, channels)
    files[pcb] = board.add(files[pcb], list(JOBS[job]), channels)
    files[DESIGN] = canonical(dict(job=job, channels=channels))
    files[BOM] = order(job, channels)
    return files


def decode(raw, job):
    from ..blind.workorder import parse

    need(type(raw) is bytes and 0 < len(raw) <= 16384, "design_size")
    try:
        data = parse(raw)
    except (TypeError, ArithmeticError, RecursionError, UnicodeError, ValueError) as exc:
        raise ValueError("invalid_json") from exc
    need(
        type(data) is dict and set(data) == {"job", "channels"} and data["job"] == job,
        "task_mismatch",
    )
    validate(job, data["channels"])
    return data["channels"]


def verify(base, job, files):
    from ..blind.workorder import digest
    from ..engineering.review import fingerprint

    if base.snapshot == files:
        raise ValueError("unchanged")
    need(DESIGN in files, "missing_design")
    channels = decode(files[DESIGN], job)
    rebuilt = compile_files(base, job, channels)
    need(files.keys() == rebuilt.keys(), "file_scope")
    need(files[BOM] == rebuilt[BOM], "bill_mismatch")
    need(files[base.paths["project"]] == base.snapshot[base.paths["project"]], "rule_change")
    need(rebuilt == files, "unaccounted_edits")
    return dict(
        job=job,
        source=base.source(),
        submitted=fingerprint(files),
        plan=digest(files[DESIGN]),
        bom=digest(files[BOM]),
        size=validate(job, channels),
    )
