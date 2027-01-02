"""Independent edits to the first global ground instance, without changing its name."""

import re
from decimal import Decimal

from ..secondread.variants import _LEX
from ..transferlab.contract import need


def controls(files, paths):
    path = paths["schematic"]
    original = files[path]
    field = b'(property "Reference" "#PWR701"'
    need(original.count(field) == 1, "ground_marker")
    first = original.index(field)
    start = original.rfind(b"(symbol (lib_id ", 0, first)
    need(start > 0, "symbol_start")
    depth = 0
    for token in _LEX.finditer(original, start):
        if token[0] == b"(":
            depth += 1
        elif token[0] == b")":
            depth -= 1
            if depth == 0:
                marker = original[start : token.end()]
                break
    else:
        raise ValueError("symbol_end")
    need(field in marker and original.count(marker) == 1, "ambiguous_symbol")
    match = re.search(rb"\(at ([0-9.]+) ([0-9.]+) 0\)", marker)
    need(match and marker.count(b'(property "Value" "GND"') == 1, "symbol_fields")
    x = Decimal(match[1].decode("ascii")) + Decimal("1.27")
    displaced = marker[: match.start(1)] + str(x).encode() + marker[match.end(1) :]
    renamed = marker.replace(b'(property "Value" "GND"', b'(property "Value" "VTEST"')
    return {
        kind: files | {path: original.replace(marker, row)}
        for kind, row in (("floating", displaced), ("rail", renamed))
    }
