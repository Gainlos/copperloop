"""Isolate the repeated, catalog-bound non-production input experiments."""

import argparse
import csv
import io
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ci import leverlab as kit
from copperloop.blind.workorder import parse
from copperloop.docking.contract import pin
from copperloop.revision import core
from copperloop.surgelab import deck, guest
from copperloop.surgelab import network as n
from copperloop.transferlab.contract import need


def inventory(visible):
    choices = {v[0] for v in n.PARTS.values()} | {x[0] for x in n.EXTRA.values()}
    records = {}
    for name, data in visible.items():
        if not name.startswith("parts/"):
            continue
        for row in csv.DictReader(io.StringIO(data.decode())):
            mpn = row["mpn"]
            if mpn not in choices:
                continue
            need(mpn not in records, "duplicate")
            pins = parse(row["pin_map"])
            records[mpn] = dict(
                footprint=row["footprint"],
                manufacturer=row["manufacturer"],
                pins=[pins[str(i + 1)] for i in range(len(pins))],
                row=pin(row),
            )
    need(set(records) == choices, "catalog")
    for ref, (mpn, nets) in n.PARTS.items():
        pins = records[mpn]["pins"]
        need(len(pins) == len(nets), "count")
        if ref.startswith("D"):
            need(pins == ["K", "A"], "polarity")
        if ref.startswith("Q"):
            need(pins == ["G", "D", "S"], "fet")
    return dict(
        stock=records,
        inputs=core._index(visible),
        graphs={k: n.circuit(k) for k in ("diode", "delay", "clamp", "missing", *n.EXTRA)},
    )


def execute(row, graphs, where, indices):
    cases = n.cases()
    jobs = {f"{k:03d}": deck.build(cases[k], graphs[cases[k][1]]) for k in indices}
    files = {k + ".cir": (data, 0o644) for k, data in jobs.items()}
    files["guest.py"] = (Path(guest.__file__).read_bytes(), 0o644)
    with tempfile.TemporaryDirectory() as tmp:
        docker = kit.public.Docker(Path(tmp))
        raw = kit.limited(
            docker,
            row["contract"],
            kit.IMAGE,
            kit.BASE + "python3 -IB guest.py",
            kit.public.bundle(files),
        )
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for entry in tar:
            base, ext = entry.name.split(".")
            need(
                entry.isfile()
                and base in jobs
                and base not in seen
                and ext in ("fail", "gz")
                and entry.size < 10_000_000,
                "guest",
            )
            with (where / entry.name).open("xb") as f:
                f.write(tar.extractfile(entry).read())
            seen.add(base)
    need(seen == set(jobs), "coverage")
    print(indices[0], len(seen), flush=True)


def batch(folder, indices, workers):
    row, files = kit.context()
    records = inventory(files)
    folder.mkdir(exist_ok=False)
    core._write_record(folder / "catalog.json", records)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [
            pool.submit(execute, row, records["graphs"], folder, indices[i : i + 12])
            for i in range(0, len(indices), 12)
        ]
        for p in pending:
            p.result()
    fails = {p.stem: p.read_text() for p in sorted(folder.glob("*.fail"))}
    core._write_record(folder / "errors.json", fails)
    need(not fails, "failed simulations")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    p.add_argument("--extend", action="store_true")
    p.add_argument("--pilot", action="store_true")
    a = p.parse_args()
    batch(
        a.folder,
        [0, 3, 6, 7, 8, 146, 176, 177, 178, 179]
        if a.pilot
        else list(range(208 if a.extend else 0, len(n.cases()))),
        a.workers,
    )
