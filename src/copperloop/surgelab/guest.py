"""Trusted fixed decks only. Never forward unfiltered simulator messages."""

import gzip
import re
import subprocess
import sys
import tarfile
from pathlib import Path


def generate():
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as out:
        for net in sorted(Path(".").glob("*.cir")):
            file = Path("data.tsv")
            file.unlink(missing_ok=True)
            result = subprocess.run(
                ["ngspice", "-n", "-b", str(net)], capture_output=True, timeout=15
            )
            log = result.stdout + result.stderr
            status = "ok"
            if result.returncode or b"ngspice-44.2 done" not in log or not file.is_file():
                status = "runtime"
            elif re.search(rb"error|failed|aborted|singular|timestep too small", log, re.I):
                status = "solver"
            if status != "ok":
                flags = [
                    k
                    for k in ("singular", "timestep", "gmin", "error", "failed", "aborted")
                    if k.encode() in log.lower()
                ]
                target = net.with_suffix(".fail")
                target.write_text(status + " " + " ".join(flags))
            else:
                target = net.with_suffix(".gz")
                target.write_bytes(gzip.compress(file.read_bytes(), compresslevel=1, mtime=0))
            out.add(target, arcname=target.name)


if __name__ == "__main__":
    generate()
