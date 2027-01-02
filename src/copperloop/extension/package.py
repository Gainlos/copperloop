"""Constrained native addendum format. Only certified project copies enter the grader."""

from ..blind.workorder import canonical, digest, parse
from ..engineering import review
from ..revision import core
from ..suite.pack import require
from . import layout, schema, schematic

PLAN = "design.json"
ORDER = "extension-bom.csv"
FORMAT = "sns07-monitor-1"


def decode(raw):
    require(type(raw) is bytes and 1 <= len(raw) <= 64_000, "design_size")
    design = parse(raw)
    require(type(design) is dict and set(design) == {"parts", "tracks"}, "design_fields")
    schema.validate(design["parts"], design["tracks"])
    return design


def bom(parts):
    lines = ["reference,value,footprint,quantity,populate"]
    for item in sorted(parts, key=lambda row: row["ref"]):
        ref = item["ref"]
        fields = (ref, item["value"], schema.footprint(ref), "1", "no" if ref == "TP101" else "yes")
        lines.append(",".join(fields))
    return ("\n".join(lines) + "\n").encode("ascii")


def compile_change(design, raw):
    delta = decode(raw)
    files = design.snapshot.copy()
    for name, module in (("pcb", layout), ("schematic", schematic)):
        path = design.paths[name]
        files[path] = module.add(files[path], **delta)
    files[PLAN] = canonical(delta)
    files[ORDER] = bom(delta["parts"])
    return files


def publish(design, raw, out):
    core._fresh(out, ())
    files = compile_change(design, raw)
    core._write_snapshot(out, files)
    require(review.files(out) == files, "export_drift")
    return dict(
        source=design.source(), submitted=review.fingerprint(files), order=digest(files[ORDER])
    )


def verify(design, files):
    # The compiler defines the permitted edit surface. Its success does not
    # establish connectivity, physical safety or electrical behavior.
    if files == design.snapshot:
        raise ValueError("unchanged")
    require(files.keys() == design.snapshot.keys() | {PLAN, ORDER}, "delivery_files")
    for path in design.snapshot.keys() - design.writable():
        require(files[path] == design.snapshot[path], "protected_file")
    delta = decode(files[PLAN])
    expected = compile_change(design, files[PLAN])
    require(files[ORDER] == expected[ORDER], "bom_disagreement")
    require(files == expected, "unaccounted_change")
    for path in design.writable():
        src = design.snapshot[path]
        before, ending = src.rsplit(b")", 1)
        require(
            files[path].startswith(before) and files[path].endswith(b")" + ending),
            "original_mutation",
        )
    return dict(
        schema=FORMAT,
        source=design.source(),
        submitted=review.fingerprint(files),
        plan=digest(files[PLAN]),
        bom=digest(files[ORDER]),
        size=schema.validate(**delta),
    )
