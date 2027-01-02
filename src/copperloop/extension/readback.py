"""Inspect the editable project after native export, refill, save and parity checks."""

from collections import Counter
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree as ET

from sexpdata import dumps

from ..blind.workorder import digest, parse
from ..board import child, children, kicad, read_board
from ..engineering import review
from ..intake import screen
from ..revision import core
from ..suite.pack import require
from . import footprints, package, schema, symbols


def libraries(base):
    lib = footprints.libraries(base.snapshot[base.paths["pcb"]])
    sym = symbols.libraries(base.snapshot[base.paths["schematic"]])
    require(not (lib.keys() & sym.keys()), "library_collision")
    return {str(Path(base.paths["project"]).parent / k): v for k, v in (lib | sym).items()}


def reports(base, files, lib, root):
    core._write_snapshot(root, files | lib)
    board = root / base.paths["pcb"]
    sch = root / base.paths["schematic"]
    cwd = board.parent
    require(kicad("version", cwd=cwd) == "10.0.8", "engine_version")
    flags = ("--format", "json", "--severity-all", "-o")
    kicad("sch", "erc", *flags, "out.erc.json", sch.name, cwd=cwd)
    kicad("sch", "export", "netlist", "--format", "kicadxml", "-o", "out.xml", sch.name, cwd=cwd)
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--schematic-parity",
        *flags,
        "out.drc.json",
        board.name,
        cwd=cwd,
    )
    raw = (cwd / "out.xml").read_bytes()
    require(not any(x in raw.upper() for x in (b"<!DOCTYPE", b"<!ENTITY")), "unexpected_network")
    xml = ET.fromstring(raw)
    pcb = read_board(board)
    erc = parse((cwd / "out.erc.json").read_bytes())
    drc = parse((cwd / "out.drc.json").read_bytes())
    issues = screen.evidence(erc, drc)
    counts = dict(
        Counter(
            f["type"]
            for f in [
                *drc["violations"],
                *drc["unconnected_items"],
                *drc["schematic_parity"],
                *(v for s in erc["sheets"] for v in s["violations"]),
            ]
        )
    )
    report = dict(
        saved=digest(board.read_bytes()),
        violations=issues,
        types=counts,
        structure=screen.circuit(xml, pcb),
    )
    return report, xml, pcb


def objects(pcb):
    """Original objects stay fixed. Regenerated zone fills may differ."""
    invariant = Counter()
    for obj in pcb[1:]:
        if not isinstance(obj, list) or not obj:
            continue
        key = str(obj[0])
        if key == "zone":
            obj = [
                v
                for v in obj
                if not isinstance(v, list)
                or str(v[0]) not in {"filled_polygon", "filled_areas_thickness", "fill_segments"}
            ]
        if key in {
            "footprint",
            "zone",
            "via",
            "segment",
            "arc",
            "setup",
            "layers",
            "gr_line",
            "gr_rect",
            "gr_arc",
            "gr_circle",
            "gr_poly",
            "rule_area",
            "group",
            "teardrop",
            "gr_text",
        }:
            invariant[(key, digest(dumps(obj).encode()))] += 1
    return invariant


def extract(xml, board, refs):
    """Derive the simulator's electrical input from symbols and saved footprint pads."""
    symbols_by_ref = {s.attrib["ref"]: s for s in xml.findall("./components/comp")}
    nets = {}
    for net in xml.findall("./nets/net"):
        for node in net.findall("node"):
            pair = (node.attrib["ref"], node.attrib["pin"])
            require(pair not in nets, "repeated_terminal")
            nets[pair] = net.attrib["name"]
    for ref, pin, net in (
        ("J1", "2", schema.INPUT),
        ("R8", "1", schema.INPUT),
        ("R8", "2", "/CTRL"),
        ("R11", "1", "/CTRL"),
        ("R11", "2", schema.GROUND),
        ("C5", "1", "/CTRL"),
        ("C5", "2", schema.GROUND),
        ("U2", "5", "/CTRL"),
    ):
        require(nets[ref, pin] == net, "old_terminal")
    for ref, expected in (("R8", "10k"), ("R11", "2.49k"), ("C5", "4.7u")):
        require(symbols_by_ref[ref].findtext("value") == expected, "old_component")
    parts = {}
    for component in children(board, "footprint"):
        fields = {prop[1]: prop[2] for prop in children(component, "property")}
        ref = fields.get("Reference")
        if ref not in refs:
            continue
        symbol = symbols_by_ref[ref]
        require(
            ref not in parts
            and symbol.findtext("footprint") == component[1] == schema.footprint(ref)
            and fields["Value"] == symbol.findtext("value"),
            "part_mismatch",
        )
        require(
            child(component, "path")[1] == "/" + schema.uid("symbol", ref)
            and child(component, "layer")[1] == "F.Cu",
            "unmatched_instance",
        )
        pads = {str(p[1]): child(p, "net")[1] for p in children(component, "pad")}
        connections = [nets[ref, str(i)] for i in range(1, len(pads) + 1)]
        require(all(pads[str(i)] == net for i, net in enumerate(connections, 1)), "new_terminal")
        loc = child(component, "at")[1:]
        parts[ref] = dict(
            ref=ref,
            value=fields["Value"],
            nets=connections,
            x=loc[0],
            y=loc[1],
            angle=(loc[2] if len(loc) > 2 else 0) % 360,
        )
    require(parts.keys() == refs, "missing_footprint")
    return [parts[ref] for ref in sorted(parts)]


def segments(pcb):
    return Counter(
        (
            child(s, "net")[1],
            child(s, "layer")[1],
            child(s, "width")[1],
            *sorted((tuple(child(s, "start")[1:]), tuple(child(s, "end")[1:]))),
        )
        for s in children(pcb, "segment")
    )


def requested(tracks):
    return Counter(
        (s["net"], s["layer"], s["width"], *sorted((tuple(a), tuple(b))))
        for s in tracks
        for a, b in pairwise(s["points"])
    )


def inspect(base, files, root):
    supplied = parse(files[package.PLAN])
    lib = libraries(base)
    before, _, old = reports(base, base.snapshot, lib, root / "original")
    require(
        not before["types"]
        and before["structure"]["circuit_sha256"] == before["structure"]["layout_sha256"],
        "unclean_reference",
    )
    after, xml, pcb = reports(base, files, lib, root / "proposed")
    known = objects(old)
    delivered = objects(pcb)
    additions = delivered - known
    delta = requested(supplied["tracks"])
    all_parts = supplied["parts"]
    extras = Counter()
    for (kind, _), n in additions.items():
        extras[kind] += n
    checks = dict(
        native=not after["types"],
        linked=not screen.blockers(after),
        original=known <= delivered,
        count=after["structure"]["linked"] == before["structure"]["linked"] + len(all_parts),
        scope=extras == Counter(footprint=len(all_parts), segment=sum(delta.values())),
        wiring=segments(pcb) == segments(old) + delta,
    )
    result = dict(libraries=review.fingerprint(lib), before=before, after=after, checks=checks)
    if not all(checks.values()):
        return result
    refs = {p["ref"] for p in all_parts}
    actual = extract(xml, pcb, refs)
    schema.topology(actual)
    checks.update(
        components=actual == sorted(all_parts, key=lambda p: p["ref"]),
        order=files[package.ORDER] == package.bom(actual),
    )
    return result | dict(parts=actual)
