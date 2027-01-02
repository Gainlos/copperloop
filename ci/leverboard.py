"""Rebuild the simulation fixture using stock KiCad library land patterns."""

import json
import tempfile
from pathlib import Path

from ci import leverlab as kit
from ci.pcba_dock import ORIGIN
from copperloop.blind.workorder import canonical
from copperloop.hubeco import native
from copperloop.leverboard import build, parts, sheet, template
from copperloop.leverlab import fixture as f
from copperloop.transferlab.contract import need


def placement(docker, row, stock):
    sites = parts.build(stock, f.PROBES[2])
    content = dict(parts=sites, ids={r: sheet.uid(r) for r in sites})
    package = kit.public.bundle(
        {
            "placement.json": (canonical(content), 0o644),
            "template.py": (Path(template.__file__).read_bytes(), 0o644),
        }
    )
    raw = kit.limited(
        docker, row["contract"], kit.IMAGE, kit.BASE + "python3 -IB template.py", package
    )
    need(raw.startswith(b"(kicad_pcb") and len(raw) < 200000, "placement")
    return build.paths(raw)


def verify(docker, row, files):
    driver = Path(native.__file__).read_bytes()
    script = b'import json,native\nnative.LAYERS="F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts"\nprint(json.dumps(native.inspect("board"),sort_keys=True))\n'
    entries = {**files, "native.py": driver, "verify.py": script}
    package = kit.public.bundle({k: (v, 0o644) for k, v in entries.items()})
    return [
        json.loads(
            kit.limited(docker, row["contract"], image, kit.BASE + "python3 -B verify.py", package)
        )
        for image in (kit.IMAGE, ORIGIN)
    ]


def execute(root, designs=None):
    from copperloop.docking.contract import pin
    from copperloop.revision import core

    base = Path(__file__).resolve().parents[1]
    core._fresh(root, (base / "docs", base / "src", base / "ci"))
    need(".." not in root.parts, "folder")
    root.mkdir(parents=True)
    row, visible = kit.context()
    stock = parts.catalog(visible)
    with tempfile.TemporaryDirectory() as tmp:
        docker = kit.public.Docker(Path(tmp))
        pcb, records = placement(docker, row, stock)
        core._write_record(root / "routing.json", dict(paths=records, board=kit.digest(pcb)))
        for group in f.PROBES if designs is None else designs:
            folder = root / pin(group)
            files = build.project(pcb, stock, group)
            core._write_snapshot(folder / "project", files)
            saved = core._read_snapshot(folder / "project", core._index(files))
            reports = verify(docker, row, saved)
            core._write_record(
                folder / "native.json",
                dict(design=group, files=core._index(saved), reports=reports),
            )
            print(
                group,
                [
                    (r["version"], r["drc"]["error"], r["erc"]["error"], r["opens"], r["parity"])
                    for r in reports
                ],
                flush=True,
            )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    execute(p.parse_args().out)
