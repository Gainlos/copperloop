"""Portable digital decoder. Unknown or ambiguous scans always have a reject code."""

import re

from ..transferlab.contract import need
from . import matrix

INVALID = 65535
FILE = "chord_decode.h"


def mask(keys):
    return sum(1 << k for k in keys)


def synthesize(slots, diodes, actions):
    seen = {}
    for keys in actions:
        code = int(matrix.signature(slots, diodes, keys), 2)
        seen[code] = INVALID if code in seen else mask(keys)
    return [seen.get(i, INVALID) for i in range(512)]


def emit(table):
    need(
        type(table) is list
        and len(table) == 512
        and all(type(n) is int and (0 <= n <= 511 or n == INVALID) for n in table),
        "decoder_table",
    )
    lines = [
        "/* Sample R0..R2 in order. In each row shift C0, C1, C2 into bit zero.",
        "   High = 1. Output bit k is physical key Kk (switch SW[k+1]). */",
        "#ifndef COPPERLOOP_CHORD_DECODE_H",
        "#define COPPERLOOP_CHORD_DECODE_H",
        "#include <stdint.h>",
        "#define CHORD_REJECT UINT16_MAX",
        "static inline uint16_t chord_decode(uint16_t scan) {",
        "    static const uint16_t keys[512] = {",
    ]
    for i in range(0, 512, 8):
        lines.append("        " + ", ".join(f"0x{n:04X}" for n in table[i : i + 8]) + ",")
    return (
        "\n".join(
            [
                *lines,
                "    };",
                "    return scan < 512 ? keys[scan] : CHORD_REJECT;",
                "}",
                "#endif",
                "",
            ]
        )
    ).encode("ascii")


def read(raw):
    need(type(raw) is bytes and len(raw) < 8192, "decoder_type")
    table = [int(v, 16) for v in re.findall(rb"0x([0-9A-F]{4})", raw)]
    need(emit(table) == raw, "decoder_source")
    return table
