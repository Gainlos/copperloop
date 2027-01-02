"""Optional host conformance probe. Only emits and builds our own immutable C template."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..transferlab.contract import need
from . import decoder


def verify(tables):
    need(0 < len(tables) <= 512, "header_count")
    lines = ["#include <stdio.h>"]
    calls = []
    for i, table in enumerate(tables):
        # Decoder values go through a bounded integer-only formatter. No input C is used.
        lines.extend(
            [
                f"#define chord_decode decode_{i}",
                decoder.emit(table).decode("ascii"),
                "#undef chord_decode",
                "#undef COPPERLOOP_CHORD_DECODE_H",
                "#undef CHORD_REJECT",
            ]
        )
        calls.append(
            f'for(unsigned int k=0;k<513;k++) printf("%u\\n",(unsigned int)decode_{i}((uint16_t)k));'
        )
    lines.extend(["int main(void) {", *calls, "return 0;", "}"])
    with TemporaryDirectory() as root:
        exe = Path(root) / "check"
        result = subprocess.run(
            ["cc", "-x", "c", "-std=c99", "-Wall", "-Werror", "-", "-o", str(exe)],
            input="\n".join(lines),
            text=True,
            cwd=root,
            capture_output=True,
            timeout=60,
        )
        need(result.returncode == 0, "compiler")
        run = subprocess.run([str(exe)], cwd=root, capture_output=True, text=True, timeout=30)
        expected = [str(k) for table in tables for k in (*table, decoder.INVALID)]
        need(run.returncode == 0 and run.stdout.splitlines() == expected, "decoder_mismatch")
        return dict(headers=len(tables), checked=len(expected), target="local-host", mcu=False)
