"""Place, route, fill, and verify the complete public development design."""

import argparse
import csv
import io
import tempfile
from pathlib import Path

from ci import leverboard as dual
from ci import leverlab as kit
from copperloop.blind.workorder import canonical, parse
from copperloop.docking.contract import pin
from copperloop.leverboard import build
from copperloop.leverboard import parts as bom
from copperloop.revision import core
from copperloop.transferlab.contract import need
from copperloop.veloboard import controls, fill, parts, routes, sheet, template

ROOT = Path(__file__).resolve().parents[1]


def catalog(visible):
    bank = {}
    for name, blob in visible.items():
        if not name.startswith("parts/"):
            continue
        for row in csv.DictReader(io.StringIO(blob.decode())):
            key = row["mpn"]
            need(key not in bank, "duplicate")
            pins = parse(row["pin_map"])
            bank[key] = dict(
                footprint=row["footprint"],
                manufacturer=row["manufacturer"],
                pins=[pins.get(str(i + 1)) for i in range(len(pins))],
                row=pin(row),
            )
    items = parts.assemble(ROOT / "docs/evaluation", bank["1715734"])
    marked = {}
    for ref, item in items.items():
        if ref.startswith("TP"):
            continue
        code = item["mpn"]
        need(
            all(item[k] == bank[code][k] for k in ("pins", "manufacturer", "footprint")), "catalog"
        )
        marked[code] = bank[code]["row"]
    return items, dict(rows=marked, jack=bank["1715734"], inputs=core._index(visible))


def run(docker, row, module, files):
    package = kit.public.bundle(
        {k: (v, 0o644) for k, v in {**files, "make.py": Path(module.__file__).read_bytes()}.items()}
    )
    raw = kit.limited(docker, row["contract"], kit.IMAGE, kit.BASE + "python3 -IB make.py", package)
    need(raw.startswith(b"(kicad_pcb") and len(raw) < 2000000, "board")
    return raw


def execute(root, *, guard=True):
    core._fresh(root, (ROOT / "docs", ROOT / "src", ROOT / "ci"))
    need(".." not in root.parts, "folder")
    root.mkdir(parents=True)
    row, visible = kit.context()
    items, record = catalog(visible)
    core._write_record(root / "catalog.json", record)
    with tempfile.TemporaryDirectory() as tmp:
        docker = kit.public.Docker(Path(tmp))
        place = dict(parts=items, ids={r: sheet.uid(r) for r in items})
        board = run(docker, row, template, {"placement.json": canonical(place)})
        pcb, wires = routes.route(board, items, guard=guard)
        core._write_record(
            root / "routes.json", dict(placement=kit.digest(board), tracks=kit.digest(pcb), **wires)
        )
        files = {
            **sheet.render(items),
            "board.kicad_pro": build.pro(),
            "board.kicad_pcb": pcb,
            "bom.csv": bom.bom({k: v for k, v in items.items() if not k.startswith("TP")}),
        }
        files["board.kicad_pcb"] = run(docker, row, fill, files)
        core._write_snapshot(root / "project", files)
        saved = core._read_snapshot(root / "project", core._index(files))
        print(pin(core._index(saved)), flush=True)
        reports = dual.verify(docker, row, saved)
        core._write_record(root / "native.json", dict(files=core._index(saved), reports=reports))
        fault = controls.opened(saved)
        failures = dual.verify(docker, row, fault)
        core._write_record(root / "opened.json", dict(files=core._index(fault), reports=failures))
        print([(r["version"], r["drc"], r["opens"]) for r in reports], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    execute(args.root, guard=not args.baseline)
