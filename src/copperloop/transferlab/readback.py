"""Independent native readback for the fixed add-on interface."""

from collections import Counter
from itertools import pairwise
from xml.etree import ElementTree as ET

from ..blind.workorder import canonical, digest, parse
from ..board import child, children, kicad, read_board
from ..intake import screen
from ..revision import core
from . import board, exporter, preservation
from .contract import JOBS, need, parts, uid


def native(base, files, root):
    core._write_snapshot(root, files)
    pcb = root / base.paths["pcb"]
    sch = root / base.paths["schematic"]
    cwd = pcb.parent
    need(kicad("version", cwd=cwd) == "10.0.8", "native_version")
    flags = ("--format", "json", "--severity-all", "-o")
    kicad("sch", "erc", *flags, "erc.json", sch.name, cwd=cwd)
    kicad(
        "sch", "export", "netlist", "--format", "kicadxml", "-o", "terminals.xml", sch.name, cwd=cwd
    )
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--schematic-parity",
        *flags,
        "drc.json",
        pcb.name,
        cwd=cwd,
    )
    raw = (cwd / "terminals.xml").read_bytes()
    need(not any(tag in raw.upper() for tag in (b"<!DOCTYPE", b"<!ENTITY")), "unexpected_xml")
    xml = ET.fromstring(raw)
    saved = read_board(pcb)
    erc = parse((cwd / "erc.json").read_bytes())
    drc = parse((cwd / "drc.json").read_bytes())
    diagnostics = dict(
        erc=[v for s in erc["sheets"] for v in s["violations"]],
        drc=drc["violations"],
        opens=drc["unconnected_items"],
        parity=drc["schematic_parity"],
    )
    items = {k: sorted(digest(canonical(v)) for v in values) for k, values in diagnostics.items()}
    record = dict(
        saved=digest(pcb.read_bytes()),
        structure=screen.circuit(xml, saved),
        violations=screen.evidence(erc, drc),
        diagnostics=digest(canonical(items)),
        types=dict(Counter(v["type"] for records in diagnostics.values() for v in records)),
    )
    return record, xml, saved


def terminals(xml):
    pins = {}
    for net in xml.findall("./nets/net"):
        for node in net.findall("node"):
            k = (node.attrib["ref"], node.attrib["pin"])
            need(k not in pins, "ambiguous_pin")
            pins[k] = net.attrib["name"]
    return pins


def read_parts(xml):
    result = {}
    for obj in xml.findall("./components/comp"):
        ref = obj.attrib["ref"]
        need(ref not in result, "reused_reference")
        result[ref] = dict(
            value=obj.findtext("value"),
            footprint=obj.findtext("footprint"),
            attributes=sorted(v.attrib["name"] for v in obj.findall("property")),
        )
    return result


def branch(job, pins, components):
    required = {}
    if job.endswith("-cc"):
        for i, source in enumerate(JOBS[job]):
            ref = f"R{i + 1}"
            required["J1", ("A5", "B5")[i]] = source
            required[ref, "1"] = source
            required[ref, "2"] = "GND"
            need(components[ref]["value"] == "5.1k", "old_value")
    elif job == "PWR05-pull":
        required = {
            ("R9", "1"): "/VCC_MCU",
            ("R9", "2"): "/SCL",
            ("J9", "1"): "/VCC_MCU",
            ("J9", "3"): "/SCL",
            ("U2", "6"): "/SCL",
            ("J9", "2"): "GND",
        }
        need(components["R9"]["value"] == "10k", "old_value")
    else:
        need(job == "CTL01-pull" and components["R6"]["value"] == "10k", "old_value")
        required = {
            ("R6", "2"): "+3.3V",
            ("R6", "1"): JOBS[job][0],
            ("U3", "23"): JOBS[job][0],
            ("SW1", "1"): JOBS[job][0],
            ("SW1", "2"): "GND",
        }
    need(all(pins.get(k) == v for k, v in required.items()), "old_topology")
    for source in JOBS[job]:
        need(
            {k for k, v in required.items() if v == source}
            == {k for k, v in pins.items() if v == source},
            "unexpected_load",
        )


def read_added(pcb, xml, proposed, positions):
    inventory = read_parts(xml)
    pins = terminals(xml)
    found = {}
    expected = {d["ref"] for d in proposed}
    for fp in children(pcb, "footprint"):
        fields = {p[1]: p[2] for p in children(fp, "property")}
        ref = fields.get("Reference")
        if ref not in expected:
            continue
        need(ref not in found and ref in inventory, "component_identity")
        instance = inventory[ref]
        flags = set(instance["attributes"])
        tp = ref.startswith("TP")
        attr = {str(t) for t in child(fp, "attr")[1:]}
        need(
            ("exclude_from_bom" in attr) == ("exclude_from_bom" in flags) == tp
            and ("exclude_from_pos_files" in attr) == tp
            and "dnp" not in attr | flags,
            "population",
        )
        need(
            fp[1] == instance["footprint"]
            and fields["Value"] == instance["value"]
            and child(fp, "path")[1] == "/" + uid("symbol", ref)
            and child(fp, "uuid")[1] == uid("footprint", ref),
            "symbol_link",
        )
        loc = child(fp, "at")[1:]
        need(
            child(fp, "layer")[1] == "B.Cu"
            and [*loc[:2], (loc[2] if len(loc) == 3 else 0) % 360] == positions[ref],
            "placement_readback",
        )
        pads = children(fp, "pad")
        need(
            len(pads) == (1 if tp else 2)
            and {str(p[1]) for p in pads} == ({"1"} if tp else {"1", "2"}),
            "pad_count",
        )
        nets = []
        for pad in sorted(pads, key=lambda p: str(p[1])):
            net = child(pad, "net")[1]
            need(net == pins[ref, str(pad[1])], "pad_assignment")
            nets.append(net)
        found[ref] = dict(ref=ref, footprint=fp[1], value=fields["Value"], nets=nets)
    need(set(found) == expected, "missing_parts")
    result = []
    for index in range(len(found) // 3):
        pair = []
        for tag in (701 + index * 2, 702 + index * 2):
            value = found[f"R{tag}"]["value"]
            need(value.endswith("k") and value[:-1].isdigit(), "read_resistance")
            pair.append(int(value[:-1]))
        result.append(dict(series_k=pair[0], shunt_k=pair[1]))
    return found, result


def trace(net, a, b, width, layer):
    return (net, layer, width, *sorted([tuple(a), tuple(b)]))


def traces(pcb):
    return Counter(
        trace(
            child(s, "net")[1],
            child(s, "start")[1:],
            child(s, "end")[1:],
            child(s, "width")[1],
            child(s, "layer")[1],
        )
        for s in children(pcb, "segment")
    )


def vias(pcb):
    return Counter(
        (
            child(v, "net")[1],
            *child(v, "at")[1:],
            child(v, "drill")[1],
            child(v, "size")[1],
            *child(v, "layers")[1:],
        )
        for v in children(pcb, "via")
    )


def inspect(job, base, files, root):
    channels = exporter.decode(files[exporter.DESIGN], job)
    before, start, old = native(base, base.snapshot, root / "original")
    need(not screen.blockers(before), "unclean_start")
    after, xml, pcb = native(base, files, root / "delivery")
    protected = preservation.compare(old, pcb)
    proposed = parts(JOBS[job], channels)
    scene = board.geometry(list(JOBS[job]), channels)
    original = read_parts(start)
    pins = terminals(start)
    branch(job, pins, original)
    expected = pins.copy()
    for part in proposed:
        for i, net in enumerate(part["nets"], 1):
            expected[part["ref"], str(i)] = net
    current = read_parts(xml)
    add_traces = Counter(
        trace(row["net"], a, b, 0.2, row["layer"])
        for row in scene["tracks"]
        for a, b in pairwise(row["points"])
    )
    add_vias = Counter((row["net"], *row["at"], 0.3, 0.6, "F.Cu", "B.Cu") for row in scene["vias"])
    checks = dict(
        native=not screen.blockers(after),
        diagnostics=before["diagnostics"] == after["diagnostics"],
        protected=protected["passed"],
        netlist=expected == terminals(xml),
        components=set(current) == set(original) | {d["ref"] for d in proposed}
        and all(current.get(k) == v for k, v in original.items()),
        wiring=traces(old) + add_traces == traces(pcb),
        via=vias(old) + add_vias == vias(pcb),
    )
    result = dict(before=before, after=after, preservation=protected, checks=checks)
    if not all(checks.values()):
        return result
    actual, values = read_added(pcb, xml, proposed, scene["placements"])
    checks.update(
        added=actual == {p["ref"]: p for p in proposed},
        bill=exporter.order(job, values) == files[exporter.BOM],
    )
    return result | dict(channels=values)
