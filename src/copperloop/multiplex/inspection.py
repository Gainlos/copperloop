"""Independent site, connectivity and value extraction for the carrier's rigid insert."""

from collections import Counter
from math import dist, isfinite

from ..blind.workorder import canonical, parse
from ..board import child, children
from ..intake import screen as intake
from ..secondread.artifacts import procurement
from ..transferlab import preservation, readback
from ..transferlab.contract import need
from . import carrier, limits

SETTINGS = "decoder.json"
BILL = "monitor-bom.csv"
ADDED = ("R3", "R4", "R5", "C1", "TP1")
SOURCE = {
    ("J1", "1"): "A",
    ("J1", "2"): "GND",
    ("J1", "3"): "B",
    ("R1", "1"): "A",
    ("R1", "2"): "GND",
    ("R2", "1"): "B",
    ("R2", "2"): "GND",
}


def thresholds(raw):
    info = parse(raw)
    need(type(info) is dict and set(info) == {"thresholds"} and raw == canonical(info), "decoder")
    cuts = info["thresholds"]
    need(
        type(cuts) is list
        and len(cuts) == 3
        and all(type(v) in (int, float) and isfinite(v) and 0 < v < 1 for v in cuts)
        and cuts[0] < cuts[1] < cuts[2],
        "thresholds",
    )
    return cuts


def decode(pins, inventory):
    """Infer topology from actual pin incidence. Neither the proposed shape nor the BOM is used."""
    need(
        set(inventory) == {"J1", "R1", "R2", *ADDED}
        and inventory["R1"]["value"] == inventory["R2"]["value"] == "100k",
        "original",
    )
    common = pins["R3", "2"]
    need(common in ("M", "P"), "mix")
    isolated = common == "M"
    required = SOURCE | {
        ("R3", "1"): "A",
        ("R3", "2"): common,
        ("R4", "1"): "B",
        ("R4", "2"): common,
        ("R5", "1"): common,
        ("R5", "2"): "P" if isolated else "GND",
        ("C1", "1"): "P",
        ("C1", "2"): "GND",
        ("TP1", "1"): "P",
    }
    need(pins == required, "connectivity")
    design = ["isolated" if isolated else "shunt"]
    for name in ADDED[:-1]:
        text = inventory[name]["value"]
        unit = "p" if name == "C1" else "k"
        need(
            text.endswith(unit)
            and text[:-1].isascii()
            and text[:-1].isdecimal()
            and not text.startswith("0"),
            "part_units",
        )
        design.append(int(text[:-1]))
    limits.validate("balanced", design)
    return design


def positions(pcb, inventory, pins):
    order = {}
    found = {}
    for obj in children(pcb, "footprint"):
        fields = {r[1]: r[2] for r in children(obj, "property")}
        ref = fields["Reference"]
        if ref not in ADDED:
            continue
        probe = ref == "TP1"
        name = "Twin:" + ("TP15" if probe else ("C0603" if ref == "C1" else "R0603"))
        attrs = set(map(str, child(obj, "attr")[1:]))
        flags = set(inventory[ref]["attributes"])
        loc = child(obj, "at")[1:]
        need(
            ref not in found
            and loc[2:] in ([], [0])
            and child(obj, "layer")[1] == "B.Cu"
            and obj[1] == name == inventory[ref]["footprint"]
            and fields["Value"] == inventory[ref]["value"]
            and (not probe or fields["Value"] == "ADC")
            and child(obj, "path")[1] == "/" + carrier.uid("symbol", ref)
            and attrs
            == ({"smd", "exclude_from_pos_files", "exclude_from_bom"} if probe else {"smd"})
            and ("exclude_from_bom" in flags) == probe
            and "dnp" not in flags,
            "mount",
        )
        found[ref] = tuple(loc[:2])
        pads = children(obj, "pad")
        need(sorted(p[1] for p in pads) == (["1"] if probe else ["1", "2"]), "pads")
        for p in pads:
            at = child(p, "at")[1:]
            offset = 0 if probe else (-0.825 if p[1] == "1" else 0.825)
            need(
                child(p, "net")[1] == pins[ref, p[1]]
                and at[:2] == [offset, 0]
                and at[2:] in ([], [0])
                and str(p[2]) == "smd"
                and str(p[3]) == ("circle" if probe else "roundrect")
                and set(child(p, "layers")[1:])
                == ({"B.Cu", "B.Mask"} if probe else {"B.Cu", "B.Mask", "B.Paste"})
                and child(p, "size")[1:] == ([1.5, 1.5] if probe else [0.8, 0.95]),
                "terminal",
            )
        order[ref] = dict(
            value=fields["Value"], footprint=name, quantity="1", populate="no" if probe else "yes"
        )
    need(set(found) == set(ADDED), "missing_part")
    x, y = found["TP1"]
    site = 1 + (x - 117.5) / 2.5
    need(y == 109 and site.is_integer() and 1 <= site <= 10, "fixture_alignment")
    need(
        found["R3"] == (x - 6.5, 105)
        and found["R4"] == (x - 6.5, 113)
        and found["C1"] == (x + 0.825, 105)
        and found["R5"] == (round(x - 3.2, 6), 109),
        "rigid_placement",
    )
    return int(site), order


def copper(old, new, design, site):
    """No free meanders. Permit only the intended straight runs on each insert."""
    original = readback.traces(old)
    actual = readback.traces(new)
    need(original <= actual and readback.vias(old) == readback.vias(new), "changed_base")
    extra = actual - original
    sensor = 115 + 2.5 * site
    mix = round(sensor - 5.675, 6)
    tip = round(sensor - 7.325, 6)
    isolated = design[0] == "isolated"
    node = "M" if isolated else "P"
    rows = []

    def run(net, a, b):
        rows.append(readback.trace(net, a, b, 0.2, "B.Cu"))

    run("A", (106, 105), (tip, 105))
    run("B", (106, 113), (tip, 113))
    run(node, (mix, 109), (mix, 113))
    run(node, (mix, 109), (round(sensor - 4.025, 6), 109))
    if isolated:
        run("M", (mix, 105), (mix, 109))
        run("P", (round(sensor - 2.375, 6), 109), (sensor, 109))
        run("P", (sensor, 105), (sensor, 109))
    else:
        for x in (mix, sensor):
            run("P", (x, 105), (x, 107))
            run("P", (x, 107), (x, 109))
        run("P", (mix, 107), (sensor, 107))
    need(Counter(rows) == extra, "unexpected_copper")
    return dict(
        segments=len(rows),
        lead_mm=round(sum(dist(a, b) for n, _, _, a, b in rows if n in ("A", "B")), 6),
        track_mm=round(sum(dist(a, b) for _, _, _, a, b in rows), 6),
    )


def inspect(base, files, root):
    first, start, old = readback.native(base, base.snapshot, root / "before")
    # The external project intake filter asks for at least five components.
    # This generated carrier has precisely one connector and two legacy pulls.
    need(
        intake.blockers(first) == ["size"]
        and first["structure"]["linked"] == 3
        and first["structure"]["nets"] == 3
        and readback.terminals(start) == SOURCE
        and all(sum(levels.values()) == 0 for levels in first["violations"].values()),
        "source",
    )
    after, xml, pcb = readback.native(base, files, root / "after")
    protected = preservation.compare(old, pcb)
    gates = dict(
        clean=not intake.blockers(after),
        diagnostics=first["diagnostics"] == after["diagnostics"],
        protected=protected["passed"],
    )
    result = dict(before=first, after=after, preservation=protected, checks=gates)
    try:
        inventory = readback.read_parts(xml)
        gates["legacy"] = all(inventory.get(k) == v for k, v in readback.read_parts(start).items())
        pins = readback.terminals(xml)
        design = decode(pins, inventory)
        gates["circuit"] = True
        site, order = positions(pcb, inventory, pins)
        gates["placement"] = True
        gates["assembly"] = procurement(files[BILL]) == order
        dimensions = copper(old, pcb, design, site)
        gates["routing"] = True
        result.update(
            design=design, site=site, geometry=dimensions, thresholds=thresholds(files[SETTINGS])
        )
        gates["decoder"] = True
    except (ValueError, KeyError, IndexError) as exc:
        gates["readback"] = False
        result["issue"] = (
            str(exc)
            if isinstance(exc, ValueError) and str(exc).isidentifier()
            else "malformed_input"
        )
    return result
