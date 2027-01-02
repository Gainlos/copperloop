"""Run two fixed numerical decks. No connection to the public evaluator."""

import argparse
import re
import tempfile
from pathlib import Path

from ci import pcba_dock as dock
from ci import pcba_public_controls as public
from copperloop.blind.workorder import digest
from copperloop.dockdiag import transient
from copperloop.docking import archive
from copperloop.revision import core
from copperloop.transferlab.contract import need

SCRIPT = """
set -eu
export HOME=/tmp
cd /tmp
ngspice --version | grep -Eo 'ngspice-[0-9.]+'
cat > input.cir
ngspice -n -b input.cir >sim.log 2>&1
cat sim.log
"""
PILOT = dict(cpus=2, memory_mb=2048, artifacts=["/app/output"])


def parse(raw):
    need(
        b"ngspice-44.2" in raw
        and not re.search(rb"error|failed|aborted|too small|singular", raw, re.I),
        "spice",
    )
    found = re.findall(rb"^(v\d+a\d+c\d+t\d+)\s*=\s*([-0-9.eE+]+)\s*$", raw, re.M)
    values = {name.decode(): round(1e6 * float(value)) for name, value in found}
    need(len(values) == len(found) == 36, "measurement_count")
    return values


def run(project):
    policy, data = archive.load(dock.ROOT / "docs/evaluation/v72")
    need(archive.project(project, policy) == data["readback"], "design")
    values = {}
    hashes = {}
    with tempfile.TemporaryDirectory() as tmp:
        docker = public.Docker(Path(tmp))
        need(docker.image(dock.ORIGIN)["Id"] == dock.ORIGIN, "image")
        for step in transient.STEPS_NS:
            deck = transient.deck(step)
            raw = dock.limited(docker, PILOT, dock.ORIGIN, SCRIPT, deck)
            values[str(step)] = parse(raw)
            hashes[str(step)] = digest(deck)
    result = transient.score(values)
    print(
        len(result),
        max(r["error_uv"] for r in result),
        max(r["step_uv"] for r in result),
        sum(r["disagreement"] for r in result),
        sum(r["within"] for r in result),
    )
    return dict(
        measured=values,
        engine="ngspice-44.2",
        image=dock.ORIGIN,
        decks=hashes,
        binding=policy["receipt"]["binding_sha256"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    core._fresh(args.out, (args.project, dock.ROOT / "docs/evaluation"))
    core._write_record(args.out, run(args.project))
