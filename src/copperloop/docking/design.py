"""One original, hand-designed low-side current monitor. Runs only inside KiCad 9."""

import csv
import io
import json
from pathlib import Path

HEADER = "TSW-102-07-G-S"
BULK = "CL31A226KPHNNNE"
PULL = "1206W4F4701T5E"
SHUNT = "WSL0805R2000FEA"
DEVICE = "ADS1015IDGSR"

# KiCad top view, local y grows down. J1 and J2 pad-pair midpoints are y=12.
# The pen return has no other path to the main ground plane than R1.
SITES = {
    "J1": (5, 10.73, 0, HEADER, ["VIN", "GND"]),
    "J2": (45, 10.73, 0, HEADER, ["VOUT", "SENSE"]),
    "J3": (19.5, 15.16, 0, "TSW-103-07-G-S", ["SDA", "SCL", "GND"]),
    "U1": (14, 11.68, 0, "TLV75533PDBVR", ["VIN", "GND", "VIN", None, "VOUT"]),
    "U2": (
        34,
        17.25,
        180,
        DEVICE,
        ["GND", None, "GND", "SENSE", "GND", None, None, "VOUT", "SDA", "SCL"],
    ),
    "R1": (39.25, 13.27, 180, SHUNT, ["SENSE", "GND"]),
    "R2": (25, 15.21, 90, PULL, ["SDA", "VOUT"]),
    "R3": (25, 20.51, -90, PULL, ["SCL", "VOUT"]),
    "C1": (10.4, 8, 90, BULK, ["VIN", "GND"]),
    "C2": (17.8, 8, 90, BULK, ["VOUT", "GND"]),
    "C3": (21.4, 8, 90, BULK, ["VOUT", "GND"]),
    "C4": (25, 8, 90, BULK, ["VOUT", "GND"]),
    "C5": (29.65, 15.825, 90, "CL10A105KO8NNNC", ["VOUT", "GND"]),
}


def target():
    # OS=0, AIN0-AIN1, PGA=101 (256 mV), continuous, DR=110, comparator disabled.
    return dict(
        address=0x48, config=(5 << 9) | (6 << 5) | 3, shunt_ohm=0.2, polarity=1, bits=12, fs_V=0.256
    )


def devices(rows):
    result = {}
    for key, (_, _, _, model, nets) in SITES.items():
        (row,) = [r for r in rows if r["mpn"] == model]
        pins = json.loads(row["pin_map"])
        if set(pins) != {str(i + 1) for i in range(len(nets))}:
            raise ValueError("pin count")
        result[key] = dict(
            mpn=model,
            footprint=row["footprint"],
            pins=[pins[str(i + 1)] for i in range(len(nets))],
            nets=nets,
        )
    return result


def outputs(root):
    from diagram import TABLE, library, render, uid
    from layout import board

    rows = []
    for p in sorted(Path("/app/given/parts").glob("*.csv")):
        with p.open(newline="", encoding="utf-8-sig") as f:
            rows.extend(csv.DictReader(f))
    parts = devices(rows)
    doc = io.StringIO()
    writer = csv.writer(doc, lineterminator="\n")
    writer.writerow(("Reference", "MPN", "Quantity"))
    writer.writerows((ref, r["mpn"], 1) for ref, r in parts.items())
    (root / "bom.csv").write_text(doc.getvalue())
    (root / "host.json").write_text(json.dumps(target(), indent=2) + "\n")
    (root / "Dock.kicad_sym").write_text(library(parts))
    (root / "sym-lib-table").write_text(TABLE)
    (root / "dock.kicad_sch").write_text(render(parts))
    board(root / "dock.kicad_pcb", parts, SITES, uid)
    rules = dict(
        min_clearance=0.15,
        min_track_width=0.15,
        min_copper_edge_clearance=0.25,
        min_through_hole_diameter=0.30,
        min_via_annular_width=0.15,
        min_via_diameter=0.6,
    )
    project = dict(
        meta=dict(filename="dock.kicad_pro", version=1),
        board=dict(design_settings=dict(rules=rules, meta=dict(version=2))),
    )
    (root / "dock.kicad_pro").write_text(json.dumps(project, indent=2) + "\n")


if __name__ == "__main__":
    outputs(Path("/app/output/dock"))
