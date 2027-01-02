"""Resolve the SNS07 symbols against its independently locked development original."""

from hashlib import sha256

from sexpdata import dumps, loads

from ..board import child, children

# v39/source-lock.json, SNS07 primary schematic. Verify before parsing *any* statement.
ORIGINAL_SHA256 = "795790f0411ccd2ffcb2fe923f65ceaf4685c47d32208436b719be9c711f94cb"


def libraries(original_schematic_bytes: bytes) -> dict[str, bytes]:
    """Return temporary siblings of the .kicad_pro, never input to a candidate."""
    if (
        type(original_schematic_bytes) is not bytes
        or sha256(original_schematic_bytes).hexdigest() != ORIGINAL_SHA256
    ):
        raise ValueError("untrusted_schematic_library_source")
    sheet = loads(original_schematic_bytes.decode("utf-8"))
    groups = {"PPG": [], "power": []}
    for symbol in children(child(sheet, "lib_symbols"), "symbol"):
        namespace, local_name = symbol[1].split(":")
        # Library files use the local name. Preserve every drawing, field and pin.
        symbol[1] = local_name
        groups[namespace].append(dumps(symbol))

    table = ["(sym_lib_table (version 7)"]
    result = {}
    for namespace, symbols in groups.items():
        filename = f"{namespace}.kicad_sym"
        table.append(
            f'  (lib (name "{namespace}") (type "KiCad") '
            f'(uri "${{KIPRJMOD}}/{filename}") (options "") (descr ""))'
        )
        # KiCad 10.0.8 uses a different format version for symbol libraries than sheets.
        header = '(kicad_symbol_lib (version 20251024) (generator "copperloop")'
        result[filename] = "\n".join([header, *symbols, ")", ""]).encode("utf-8")
    result["sym-lib-table"] = "\n".join([*table, ")", ""]).encode("utf-8")
    return result
