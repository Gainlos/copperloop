"""Inspect the actual saved C5 branch. This module runs in a networkless worker."""

from pathlib import Path
from xml.etree import ElementTree as ET

from sexpdata import dumps

from ..blind.workorder import canonical, digest, parse
from ..board import child, children, kicad, read_board
from ..intake import screen
from ..suite.pack import require
from . import project

PINS = {
    "J1.2": "/LED_PWM",
    "R8.1": "/LED_PWM",
    "R8.2": "/CTRL",
    "R11.1": "/CTRL",
    "C5.1": "/CTRL",
    "U2.5": "/CTRL",
    "R11.2": "GND",
    "C5.2": "GND",
}


def branch(xml, board, value):
    refs = {"C5": value, "R8": "10k", "R11": "2.49k"}
    parts = {item.attrib["ref"]: item for item in xml.findall("./components/comp")}
    require(all(parts[k].findtext("value") == v for k, v in refs.items()), "component_values")
    require(parts["C5"].findtext("footprint") == project.LAND, "land_pattern")
    nets = {}
    for wire in xml.findall("./nets/net"):
        for node in wire.findall("node"):
            token = node.attrib["ref"] + "." + node.attrib["pin"]
            if token in PINS:
                require(token not in nets, "ambiguous_net")
                nets[token] = wire.attrib["name"]
    require(nets == PINS, "wrong_connections")
    actual = {}
    cap = None
    for part in children(board, "footprint"):
        props = {prop[1]: prop for prop in children(part, "property")}
        if "Reference" not in props:
            continue
        ref = props["Reference"][2]
        if ref in refs:
            require(props["Value"][2] == refs[ref], "wrong_pcb_value")
        if ref == "C5":
            require(cap is None and part[1] == project.LAND, "wrong_part")
            cap = props["Value"]
        for pad in children(part, "pad"):
            pin = ref + "." + str(pad[1])
            if pin in PINS:
                require(pin not in actual, "duplicate_pad")
                actual[pin] = child(pad, "net")[1]
    require(actual == PINS and cap is not None, "pads")
    # Read the saved artifact first. Only then mask the permitted value in both
    # parsed trees to prove the rest of the design matches the independent baseline.
    obs = screen.circuit(xml, board)
    measured = cap[2]
    cap[2] = project.BASE
    parts["C5"].find("value").text = project.BASE
    restored = screen.circuit(xml, board)
    require(
        restored["circuit_sha256"] == restored["layout_sha256"] == project.CIRCUIT,
        "network_changed",
    )
    return dict(
        value=measured,
        structure=obs,
        pads=digest(canonical(actual)),
        normalized=digest(dumps(board).encode()),
        restored=restored["circuit_sha256"],
    )


def issue_profile(erc, drc):
    """Compare the multiset of actual findings, omitting engine-generated item UUIDs."""

    def issue(item):
        features = [(r.get("description"), r.get("pos")) for r in item.get("items", [])]
        return digest(
            canonical(
                [
                    item["type"],
                    item["severity"],
                    item.get("excluded", False),
                    item.get("description"),
                    features,
                ]
            )
        )

    erc_issues = [issue(v) for s in erc["sheets"] for v in s["violations"]]
    drc_issues = [issue(v) for v in drc["violations"]]
    return digest(canonical([sorted(erc_issues), sorted(drc_issues)]))


def readback(root: Path, paths, value):
    pcb = root / paths["pcb"]
    sch = root / paths["schematic"]
    cwd = pcb.parent
    flags = ("--format", "json", "--severity-all", "-o")
    require(kicad("version", cwd=root) == "10.0.8", "wrong_engine")
    kicad("sch", "erc", *flags, "initial.erc.json", sch.name, cwd=cwd)
    kicad("sch", "export", "netlist", "--format", "kicadxml", "-o", "export.xml", sch.name, cwd=cwd)
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--schematic-parity",
        *flags,
        "saved.drc.json",
        pcb.name,
        cwd=cwd,
    )
    xml = (cwd / "export.xml").read_bytes()
    require(b"<!DOCTYPE" not in xml.upper() and b"<!ENTITY" not in xml.upper(), "unsafe_netlist")
    erc = parse((cwd / "initial.erc.json").read_bytes())
    drc = parse((cwd / "saved.drc.json").read_bytes())
    captured = branch(ET.fromstring(xml), read_board(pcb), value)
    return dict(
        **captured,
        violations=screen.evidence(erc, drc),
        saved=digest(pcb.read_bytes()),
        profile=issue_profile(erc, drc),
    )


def check(current, baseline, expected, value):
    require(
        baseline["saved"] == expected["saved_sha256"]
        and baseline["structure"] == expected["structure"]
        and baseline["violations"] == expected["violations"]
        and baseline["value"] == project.BASE,
        "baseline_drift",
    )
    require(
        current["value"] == value
        and current["restored"] == baseline["restored"] == project.CIRCUIT,
        "branch_drift",
    )
    require(
        current["normalized"] == baseline["normalized"]
        and current["pads"] == baseline["pads"] == digest(canonical(PINS)),
        "changed_saved_project",
    )
    require(
        not screen.blockers(current)
        and current["violations"] == baseline["violations"]
        and current["profile"] == baseline["profile"],
        "diagnostics_drift",
    )
    require(
        current["structure"]["circuit_sha256"] == current["structure"]["layout_sha256"],
        "not_linked",
    )
    return True
