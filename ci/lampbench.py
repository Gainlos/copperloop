"""Host-only isolated relay sweeps with one local raw recording per case."""

import argparse
import gzip
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ci import leverlab as kit
from copperloop.blind.workorder import digest
from copperloop.lampbench import deck
from copperloop.leverboard import runner as lever
from copperloop.lightlab import runner as lamp
from copperloop.revision import core
from copperloop.transferlab.contract import need

SCRIPT = (
    kit.BASE
    + """
ngspice -n -b trial.cir > transient.log 2>&1
grep -Fq 'ngspice-44.2 done' transient.log
if grep -Eiq 'error|failed|aborted|singular|timestep too small' transient.log;then exit 1;fi
gzip -n -1c data.tsv
"""
)


def execute(row, graphs, args, where):
    started = time.monotonic()
    data = deck.netlist(graphs[args[0]], args)
    package = kit.public.bundle({"trial.cir": (data, 0o644)})
    with tempfile.TemporaryDirectory() as tmp:
        docker = kit.public.Docker(Path(tmp))
        result = kit.limited(docker, row["contract"], kit.IMAGE, SCRIPT, package)
    with where.open("xb") as stream:
        stream.write(result)
    print(
        where.name,
        digest(gzip.decompress(result)),
        round(time.monotonic() - started, 2),
        flush=True,
    )


def batch(folder, source, inputs, workers):
    row, visible = kit.context()
    need(
        core._index(visible) == core._read_record(source / "v92" / "palette.json")["source"],
        "input",
    )
    graphs = lamp.load(source / "v92")[0]["circuits"]
    info = lever.load(source / "v89")
    for i in (0, 1, 2):
        values = lever.f.PROBES[i]
        need(values == (deck.LOW, deck.ISOLATED, deck.NORMAL)[i], "control")
        lever.saved(info, inputs / lever.pin(values) / "project", i)
    folder.mkdir(exist_ok=False)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [
            pool.submit(execute, row, graphs, c, folder / f"{i:02d}.tsv.gz")
            for i, c in enumerate(deck.sweep())
        ]
        failures = {}
        for i, p in enumerate(pending):
            try:
                p.result()
            except Exception as e:
                failures[str(i)] = type(e).__name__
    core._write_record(folder / "errors.json", failures)
    need(not failures, "failed simulations")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("lever", type=Path)
    p.add_argument("--archive", type=Path, default=Path("docs/evaluation"))
    p.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    a = p.parse_args()
    batch(a.folder, a.archive, a.lever, a.workers)
