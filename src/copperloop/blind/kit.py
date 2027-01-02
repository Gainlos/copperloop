"""Public CAD writer. Only allowlisted functions and constants reach a participant."""

import inspect
from pathlib import Path
from types import SimpleNamespace

from ..assembly import schematic as symbols
from ..assembly.verify import BOM, PCB, SCH
from ..design import contract, render
from ..design.contract import decode
from ..design.render import compile_design
from ..functional import fixture
from . import inventory
from .inventory import export_bom
from .workorder import PROTOCOL, canonical, check, digest

PORTS = contract.PORTS | {"J3": ("A", "GND")}
LOCATIONS = contract.LOCATIONS | {"J3": (21, 17, "V")}
VALUES = {**contract.VALUES, "C": [value for value in contract.VALUES["C"] if value.endswith("n")]}
FILES = ("design.json", PCB, SCH, BOM)


def artifacts(task_id, raw):
    data = decode(raw, stock=VALUES)
    pcb, sch = compile_design(SimpleNamespace(key=task_id), data, ports=PORTS, locations=LOCATIONS)
    return {"design.json": raw, PCB: pcb, SCH: sch, BOM: export_bom(data["bom"], data["place"])}


def writer(task_id):
    # Collect source from our installed package only. The verifier never imports
    # or executes participant code. Exercise this export under python -I in CI.
    pieces = [
        '''"""Standalone KiCad interchange writer. Run python3 cad.py design.json delivery."""
import csv, io, json, re, sys
from uuid import NAMESPACE_URL, uuid5
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
'''
    ]
    for module, names in [
        (symbols, "STYLE HIDDEN FLAGS STROKE"),
        (contract, "GRID SIZE PITCH EDGE GAP NETS LAYERS MAX_PARTS MAX_LINES MAX_BYTES BLANK"),
        (inventory, "FIXED_PORTS"),
        (render, "ORIGIN WIDTH HEADER"),
    ]:
        pieces.extend(f"{k} = {getattr(module, k)!r}" for k in names.split())
    constants = dict(PORTS=PORTS, LOCATIONS=LOCATIONS, VALUES=VALUES, PCB=PCB, SCH=SCH, BOM=BOM)
    pieces.extend(f"{k} = {v!r}" for k, v in constants.items())
    for fn in (
        fixture.InvalidArtifact,
        fixture._id,
        contract.endpoints,
        contract._point,
        contract._require,
        contract.validate,
        decode,
        symbols._uuid,
        symbols._library,
        symbols._device,
        symbols.draw_schematic,
        render.position,
        render.xy,
        render._footprint,
        compile_design,
        inventory._component_type,
        export_bom,
        artifacts,
    ):
        pieces.append(inspect.getsource(fn))
    pieces.append(f"""
if __name__ == "__main__":
    if len(sys.argv)!=3:
        raise SystemExit("usage: python3 cad.py design.json delivery")
    result=artifacts({task_id!r},Path(sys.argv[1]).read_bytes())
    folder=Path(sys.argv[2])
    folder.mkdir(exist_ok=False)
    for name,data in result.items():
        (folder/name).write_bytes(data)
""")
    return "\n".join(pieces).encode()


def bundle(task):
    check(task)
    return {
        "requirements.json": canonical(
            {
                "protocol": PROTOCOL,
                **task,
                "ports": PORTS,
                "fixed": LOCATIONS,
                "stock": {
                    label: contract.STOCK[label] for labels in VALUES.values() for label in labels
                },
                "budget_cents": inventory.BUDGET_CENTS,
                "lot": inventory.LOT,
            }
        ),
        "cad.py": writer(task["id"]),
        "instruction.md": Path(__file__).with_name("instruction.md").read_bytes(),
        "design.json": canonical(contract.BLANK),
    }


def bundle_id(task):
    return digest(canonical({k: digest(v) for k, v in bundle(task).items()}))


def write(folder, files):
    folder.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        (folder / name).write_bytes(data)
