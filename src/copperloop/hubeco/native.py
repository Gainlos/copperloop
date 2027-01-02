"""Inspect a copy only, regenerating artifacts at KiCad's native boundary."""

import collections
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

LAYERS = "F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,In5.Cu,In6.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts"


def command(*args):
    result = subprocess.run(["kicad-cli", *args], capture_output=True, check=True, timeout=40)
    return result.stdout.decode().strip()


def describe(rows):
    return {
        level: dict(collections.Counter(row["type"] for row in rows if row["severity"] == level))
        for level in ("error", "warning")
    }


def identify(rows):
    return sorted(
        hashlib.sha256(
            json.dumps(
                [
                    r["type"],
                    r["description"],
                    sorted([item.get("uuid"), item["description"]] for item in r["items"]),
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        for r in rows
        if r["severity"] == "error"
    )


def inspect(stem):
    version = command("version")
    dest = Path("/tmp/config/kicad") / version.rsplit(".", 1)[0]
    dest.mkdir(exist_ok=True, parents=True)
    for name in ("fp-lib-table", "sym-lib-table"):
        file = Path("/usr/share/kicad/template") / name
        if file.exists():
            shutil.copyfile(file, dest / name)
    board = stem + ".kicad_pcb"
    schematic = stem + ".kicad_sch"
    if version == "9.0.8":
        import pcbnew as pcb

        doc = pcb.LoadBoard(board)
        for zone in doc.Zones():
            zone.UnFill()
        pcb.ZONE_FILLER(doc).Fill(doc.Zones())
        pcb.SaveBoard(board, doc)
        refill = []
    elif version == "10.0.8":
        refill = ["--refill-zones", "--save-board"]
    else:
        raise RuntimeError("unknown KiCad")
    command("pcb", "drc", *refill, "--schematic-parity", "--format", "json", "-o", "d.json", board)
    command("sch", "erc", "--format", "json", "-o", "e.json", schematic)
    command("sch", "export", "netlist", "--format", "kicadxml", "-o", "nets.xml", schematic)
    command("pcb", "export", "gerbers", "--no-protel-ext", "-l", LAYERS, "-o", "fab/", board)
    command("pcb", "export", "drill", "--format", "excellon", "-o", "fab/", board)
    drc = json.loads(Path("d.json").read_text())
    erc = json.loads(Path("e.json").read_text())
    gbr = sorted(
        p.name.removeprefix(stem + "-")
        for p in Path("fab").glob("*.gbr")
        if b"M02*" in p.read_bytes()
    )
    drills = [
        f
        for f in Path("fab").glob("*.drl")
        if b"M48" in f.read_bytes() and b"M30" in f.read_bytes()
    ]
    xml = ElementTree.parse("nets.xml")
    connections = sorted(
        [net.get("name"), n.get("ref"), n.get("pin")]
        for net in xml.findall("nets/net")
        if not net.get("name").startswith("unconnected-")
        for n in net.findall("node")
    )
    return dict(
        version=version,
        refilled=True,
        errors=identify(drc["violations"]),
        drc=describe(drc["violations"]),
        erc=describe([r for s in erc["sheets"] for r in s["violations"]]),
        opens=len(drc["unconnected_items"]),
        parity=len(drc["schematic_parity"]),
        gerbers=gbr,
        excellon=len(drills),
        components=len(xml.findall("components/comp")),
        connections=len(connections),
        pinout=hashlib.sha256(json.dumps(connections).encode()).hexdigest(),
    )


if __name__ == "__main__" and sys.argv[1:] in (["board"], ["hub"]):
    print(json.dumps(inspect(sys.argv[1]), sort_keys=True))
