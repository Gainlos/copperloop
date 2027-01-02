"""Regenerate compact, sealed cross-solver receipts without invoking any model."""

import argparse
import csv
import gzip
import io
import tempfile
from pathlib import Path

from ci import leverlab as kit
from ci.lampbench import SCRIPT
from copperloop.blind.workorder import digest, parse
from copperloop.docking.contract import pin
from copperloop.railbench import circuit as c
from copperloop.railbench import engine, replay
from copperloop.revision import core
from copperloop.transferlab.contract import need


def inventory(visible):
    votes = set(c.INJECT.values()) | set(c.BOTTOM.values()) | {v[0] for v in c.PARTS.values()}
    data = {}
    for name, raw in visible.items():
        if name.startswith("parts/"):
            for row in csv.DictReader(io.StringIO(raw.decode())):
                code = row["mpn"]
                if code not in votes:
                    continue
                need(code not in data, "duplicate")
                pins = parse(row["pin_map"])
                data[code] = dict(
                    manufacturer=row["manufacturer"],
                    footprint=row["footprint"],
                    row=pin(row),
                    pins=[pins[str(i + 1)] for i in range(len(pins))],
                )
    need(votes == set(data), "inventory")
    for code, nets in c.PARTS.values():
        need(len(nets) == len(data[code]["pins"]), "terminals")
    need(
        data["LM5164DDAR"]["pins"]
        == ["GND", "VIN", "EN/UVLO", "RON", "FB", "PGOOD", "BST", "SW", "EP"],
        "buck",
    )
    need(data["TPS7A2450DBVR"]["pins"] == ["VIN", "GND", "EN", "NC", "VOUT"], "ldo")
    return dict(stock=data, source=core._index(visible))


def capture(root):
    row, visible = kit.context()
    root.mkdir(exist_ok=False)
    core._write_record(root / "catalog.json", inventory(visible))
    reports = []
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        docker = kit.public.Docker(tmp)
        kernel = engine.compile_local(tmp)
        for k, (bottom, cap, mutation) in enumerate(
            [(r, c1, False) for r in c.BOTTOM for c1 in c.INJECT] + [(51000, 2200, True)]
        ):
            trace = engine.simulate(kernel, (bottom, cap, "nominal", 45, 8), 10, 1)
            data = replay.deck(trace, mutation)
            result = kit.limited(
                docker,
                row["contract"],
                kit.IMAGE,
                SCRIPT,
                kit.public.bundle({"trial.cir": (data, 0o644)}),
            )
            raw = gzip.decompress(result)
            with (root / f"{k}.gz").open("xb") as f:
                f.write(result)
            record = dict(
                trace=pin(trace),
                net=digest(data),
                observed=digest(raw),
                mutation=mutation,
                case=trace["case"],
                **replay.compare(trace, raw),
            )
            print(k, record["micro"], flush=True)
            reports.append(record)
    core._write_record(root / "replay.json", dict(reports=reports))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    capture(p.parse_args().folder)
