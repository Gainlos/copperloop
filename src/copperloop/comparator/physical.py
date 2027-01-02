"""Recover the actual circuit from a fresh netlist, saved pads and populated BOM."""

from math import dist

from ..board import child, children
from ..transferlab import readback
from ..transferlab.contract import need
from . import assembly, behavior

# Independent DBV and connector pin oracle, not derived from the exporter.
WIRING = {
    "U1": ("OUT", "GND", "REF", "SENSE", "VDD"),
    "J1": ("VDD", "GND", "SENSE", "OUT"),
    "C1": ("VDD", "GND"),
    "R1": ("VDD", "REF"),
    "R2": ("REF", "GND"),
    "R3": ("OUT", "REF"),
    "R4": ("VDD", "OUT"),
}
DBV = ((-1.3, -0.95), (-1.3, 0), (-1.3, 0.95), (1.3, 0.95), (1.3, -0.95))


def schema(xml):
    parts = readback.read_parts(xml)
    expected = set(WIRING) if "R4" in parts else set(WIRING) - {"R4"}
    need(parts.keys() == expected, "population")
    pins = {(ref, str(i)): name for ref in expected for i, name in enumerate(WIRING[ref], 1)}
    need(readback.terminals(xml) == pins, "pinout")
    uid = parts["U1"]["value"]
    drive = {"TLV7031DBVR": "output", "TLV7041DBVR": "open_collector"}
    need(uid in drive, "device")
    drivers = [
        n.attrib.get("pintype")
        for n in xml.findall("./nets/net/node")
        if n.attrib["ref"] == "U1" and n.attrib["pin"] == "1"
    ]
    need(drivers == [drive[uid]], "drive")
    need(parts["J1"]["value"] == "Monitor" and parts["C1"]["value"] == "100nF", "bypass")
    values = []
    for n, axis in enumerate(
        (behavior.DIVIDERS, behavior.DIVIDERS, behavior.FEEDBACK, behavior.PULLUPS), 1
    ):
        ref = f"R{n}"
        if ref not in parts:
            values.append(0)
            continue
        table = {f"{v}k": v for v in axis if v}
        raw = parts[ref]["value"]
        need(raw in table, "resistor")
        values.append(table[raw])
    return [uid, *values], parts, pins, drivers[0]


def footprint(name):
    return "Compass:" + {"U": "SOT23_5_DBV", "J": "Header4", "R": "R0603", "C": "C0603"}[name[0]]


def geometry(board, parts, pins):
    pads = {}
    refs = set()
    for item in children(board, "footprint"):
        props = {p[1]: p[2] for p in children(item, "property")}
        ref = props.get("Reference")
        need(ref in parts and ref not in refs and props.get("Value") == parts[ref]["value"], "part")
        refs.add(ref)
        need(
            item[1] == parts[ref]["footprint"] == footprint(ref)
            and child(item, "layer")[1] == "F.Cu",
            "package",
        )
        center = child(item, "at")[1:]
        x, y = center[:2]
        angle = center[2] if len(center) > 2 else 0
        need(angle in (0, 180) and (ref != "U1" or angle == 0), "orientation")
        direction = 1 if angle == 0 else -1
        for p in children(item, "pad"):
            k = (ref, str(p[1]))
            need(k not in pads and k in pins and pins[k] == child(p, "net")[1], "board_pin")
            dx, dy = child(p, "at")[1:3]
            pads[k] = (round(x + direction * dx, 6), round(y + direction * dy, 6))
            if ref == "U1":
                need(
                    (dx, dy) == DBV[int(p[1]) - 1]
                    and child(p, "size")[1:] == [1.1, 0.6]
                    and set(child(p, "layers")[1:]) == {"F.Cu", "F.Paste", "F.Mask"},
                    "dbv_geometry",
                )
    need(refs == parts.keys() and pads.keys() == pins.keys(), "completeness")
    supply = {pads["C1", "1"], pads["U1", "5"]}
    length = 0
    bypass = None
    tracks = children(board, "segment")
    for line in tracks:
        a, b = (tuple(child(line, n)[1:]) for n in ("start", "end"))
        length += dist(a, b)
        if (
            {a, b} == supply
            and child(line, "net")[1] == "VDD"
            and child(line, "layer")[1] == "F.Cu"
        ):
            bypass = round(dist(a, b), 6)
    need(bypass is not None and 0 < bypass <= 2.5, "supply_lead")
    zone = child(board, "zone")
    need(
        child(zone, "net")[1] == "GND"
        and child(zone, "layer")[1] == "B.Cu"
        and children(zone, "filled_polygon"),
        "plane",
    )
    return dict(
        segments=len(tracks),
        vias=len(children(board, "via")),
        lead_mm=bypass,
        length_mm=round(length, 6),
        pads=len(pads),
        filled=len(children(zone, "filled_polygon")),
    )


def inspect(base, files, root):
    measured, xml, board = readback.native(base, files, root)
    result = dict(engine=measured)
    if any(sum(levels.values()) for levels in measured["violations"].values()):
        return dict(result, issue="diagnostics")
    try:
        design, parts, pins, drive = schema(xml)
        shape = geometry(board, parts, pins)
        result.update(design=design, geometry=shape, drive=drive)
        rows = ["reference,value,footprint,quantity,populate"] + [
            f"{ref},{parts[ref]['value']},{footprint(ref)},1,yes" for ref in sorted(parts)
        ]
        need(files.get("bom.csv") == ("\n".join(rows) + "\n").encode(), "procurement")
        # Limit this track to byte-identical controlled assemblies, including libraries and rules.
        need(files == assembly.emit(design), "protected_template")
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        result["issue"] = str(exc) if str(exc).isidentifier() else "invalid_assembly"
    return result
