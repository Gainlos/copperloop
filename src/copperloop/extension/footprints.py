"""Local KiCad comparison libraries from the frozen SNS07 development board.

These references test consistency with embedded baseline footprints. They grant
no assurance about upstream library revisions or the availability of a part.
"""

import re
from hashlib import sha256

from sexpdata import Symbol, dumps, loads

from ..board import child, children

BOARD_SHA256 = "b6481ada989f2f04ea0f727649fb5234e1f0b6f0449d201674a87265e6113f1f"
# Use the unmodified SOIC instance U2. U1.4 has a board-specific zone override.
_MASTERS = ("R8", "C1", "C5", "J1", "TP5", "Q1", "U2", "D1", "D2", "H1")


def _angle(at):
    return at[3] if len(at) > 3 else 0


def _module(fp, name, version):
    """Remove placement and instance metadata from one front-side source footprint."""
    if child(fp, "layer")[1] != "F.Cu":
        raise ValueError("unexpected_template_layer")
    rotation = _angle(child(fp, "at"))
    module = [Symbol("footprint"), name, version, [Symbol("generator"), "copperloop"]]
    for row in fp[2:]:
        kind = str(row[0])
        if kind in {"uuid", "at", "path"}:
            continue
        entry = [v for v in row if not isinstance(v, list) or str(v[0]) not in {"net", "uuid"}]
        if kind == "property" and entry[1] in {"Reference", "Value"}:
            entry[2] = "REF**" if entry[1] == "Reference" else name
        if kind in {"property", "pad", "fp_text"}:
            # Pad centres and graphics are already in footprint coordinates.
            # Only text and pad angles still refer to the board axes.
            at = child(entry, "at")
            entry[entry.index(at)] = [*at[:3], (_angle(at) - rotation) % 360]
        module.append(entry)
    return (dumps(module) + "\n").encode()


def libraries(original_board_bytes: bytes) -> dict[str, bytes]:
    """Return project-relative local library files for an isolated verification copy."""
    if (
        type(original_board_bytes) is not bytes
        or sha256(original_board_bytes).hexdigest() != BOARD_SHA256
    ):
        raise ValueError("unexpected_footprint_source")
    board = loads(original_board_bytes.decode())
    templates = {}
    for fp in children(board, "footprint"):
        (ref,) = [p[2] for p in children(fp, "property") if p[1] == "Reference"]
        templates[ref] = fp
    if {templates[ref][1] for ref in _MASTERS} != {fp[1] for fp in templates.values()}:
        raise ValueError("incomplete_footprint_coverage")

    files = {}
    libraries_used = set()
    for ref in _MASTERS:
        fp = templates[ref]
        if not re.fullmatch(r"\w[\w.-]*:\w[\w.-]*", fp[1], re.ASCII):
            raise ValueError("invalid_footprint_name")
        library, name = fp[1].split(":")
        libraries_used.add(library)
        files[f"{library}.pretty/{name}.kicad_mod"] = _module(fp, name, child(board, "version"))
    table = [Symbol("fp_lib_table"), [Symbol("version"), 7]]
    for library in sorted(libraries_used):
        table.append(
            [
                Symbol("lib"),
                [Symbol("name"), library],
                [Symbol("type"), "KiCad"],
                [Symbol("uri"), "${KIPRJMOD}/" + library + ".pretty"],
                [Symbol("options"), ""],
                [Symbol("descr"), "SNS07 baseline"],
            ]
        )
    files["fp-lib-table"] = (dumps(table) + "\n").encode()
    return files
