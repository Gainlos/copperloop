"""The only code copied to the participant, besides the three design files."""

import hashlib
import json
import os
import sys
import tarfile
from pathlib import Path

NAMES = (
    "Dock.kicad_sym",
    "bom.csv",
    "dock.kicad_pcb",
    "dock.kicad_pro",
    "dock.kicad_sch",
    "host.json",
    "sym-lib-table",
)
CODE = ("design.py", "layout.py", "diagram.py", "delivery.py")


def check():
    if os.getuid() != 65532 or os.getgid() != 65532:
        raise ValueError("agent identity")
    if any(
        os.access(p, os.R_OK)
        for p in ("/tests", "/solution", "/var/run/docker.sock", "/app/runs", "/app/src")
    ):
        raise ValueError("unexpected inputs")
    if sorted(os.listdir("/app")) != ["given", "output"] or list(Path("/app/output").iterdir()):
        raise ValueError("unexpected project")
    if list(Path("/logs/verifier").glob("*")):
        raise ValueError("nonempty logs")
    paths = [
        Path("/tmp/instruction.md"),
        *sorted(p for p in Path("/app/given").rglob("*") if p.is_file()),
    ]
    expected = json.loads(Path("/tmp/visible.json").read_text())
    actual = {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if not p.is_symlink()
    }
    if expected != actual:
        raise ValueError("visible materials")


def send():
    root = Path("/app/output/dock")
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|", format=tarfile.USTAR_FORMAT) as out:
        for name in NAMES:
            p = root / name
            if p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1:
                raise ValueError("project member")
            rec = tarfile.TarInfo(name)
            rec.size = p.stat().st_size
            if not 0 < rec.size <= 8 * 1024**2:
                raise ValueError("project size")
            with p.open("rb") as stream:
                out.addfile(rec, stream)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check()
    elif sys.argv[1] == "send":
        send()
    else:
        raise ValueError("wrong stage")
