"""One isolated KiCad engineering intake. Never return a net name or reference."""

import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from ..blind.workorder import canonical, digest, parse
from ..board import child, children, kicad, read_board
from . import fetch

STAGES = ("sources", "version", "erc", "netlist", "drc", "reports", "connectivity")
GROUPS = ("erc", "drc", "opens", "parity")
LEVELS = ("error", "warning", "other", "excluded_error", "excluded_other")


def bins(findings):
    counts = dict.fromkeys(LEVELS, 0)
    for item in findings:
        if not item.get("type") or not isinstance(item.get("severity"), str):
            raise ValueError("invalid_finding")
        excluded = item.get("excluded", False)
        if type(excluded) is not bool:
            raise ValueError("exclusion")
        level = item["severity"]
        if excluded:
            name = "excluded_error" if level == "error" else "excluded_other"
        else:
            name = level if level in {"error", "warning"} else "other"
        counts[name] += 1
    return counts


def evidence(erc, drc):
    if not erc["sheets"] or not all(
        isinstance(a, list)
        for a in (
            drc["violations"],
            drc["unconnected_items"],
            drc["schematic_parity"],
            *(sheet["violations"] for sheet in erc["sheets"]),
        )
    ):
        raise ValueError("report_shape")
    return dict(
        erc=bins(v for s in erc["sheets"] for v in s["violations"]),
        drc=bins(drc["violations"]),
        opens=bins(drc["unconnected_items"]),
        parity=bins(drc["schematic_parity"]),
    )


def groups(pins):
    """Invariant under net renaming, label aliases, footprint order and pad order."""
    by_net = defaultdict(set)
    for key, net in pins.items():
        if net:
            by_net[net].add(key)
    return {tuple(sorted(g)) for g in by_net.values() if len(g) > 1}


def circuit(xml, board):
    parts = {}
    electrical = {}
    for item in xml.findall("./components/comp"):
        ref = item.attrib["ref"]
        if not ref or ref in parts:
            raise ValueError("ambiguous_component")
        parts[ref] = (item.findtext("footprint", ""), item.findtext("value", ""))
    for wire in xml.findall("./nets/net"):
        for item in wire.findall("node"):
            key = (item.attrib["ref"], item.attrib["pin"])
            if key[0] not in parts or key in electrical:
                raise ValueError("ambiguous_schematic_pin")
            electrical[key] = wire.attrib["code"]
    if not parts or not electrical:
        raise ValueError("missing_netlist")
    physical = {}
    board_pins = {}
    for fp in children(board, "footprint"):
        props = {p[1]: p[2] for p in children(fp, "property")}
        ref = props.get("Reference")
        if ref not in parts:
            continue
        if ref in physical:
            raise ValueError("ambiguous_footprint")
        physical[ref] = (fp[1], props["Value"])
        for pad in children(fp, "pad"):
            pin = str(pad[1])
            if not pin:
                continue
            key = (ref, pin)
            name = child(pad, "net")[1] if children(pad, "net") else ""
            if board_pins.setdefault(key, name) != name:
                raise ValueError("ambiguous_board_pin")
    schema = groups(electrical)
    layout = groups(board_pins)
    return dict(
        parts=len(parts),
        linked=len(physical),
        nets=len(schema),
        unmatched=len(set(parts) - set(physical)),
        changed=sum(parts[ref] != pair for ref, pair in physical.items()),
        differences=len(schema ^ layout),
        circuit_sha256=digest(canonical([parts, sorted(schema)])),
        layout_sha256=digest(canonical([physical, sorted(layout)])),
    )


def blockers(scan):
    if scan.get("issue") is not None:
        return ["unresolved"]
    reasons = []
    for key in GROUPS:
        group = scan["violations"][key]
        if (
            group["error"]
            or group["excluded_error"]
            or group["other"]
            or (key in ("opens", "parity") and group["warning"])
        ):
            reasons.append(key)
    state = scan["structure"]
    if state["linked"] < 5 or state["nets"] < 3:
        reasons.append("size")
    if state["unmatched"] or state["changed"]:
        reasons.append("components")
    if state["differences"]:
        reasons.append("connections")
    return reasons


def scan(entry, source, folder):
    stage = "sources"
    result = {"id": entry["id"], "issue": None}
    try:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for file in source["files"]:
                rel = file["path"]
                blob = (folder / rel).read_bytes()
                fetch._verify(blob, file)
                destination = root / rel
                destination.parent.mkdir(exist_ok=True, parents=True)
                destination.write_bytes(blob)
            board = root / entry["pcb"]
            sch = root / entry["schematic"]
            cwd = board.parent
            if (
                board.with_suffix(".kicad_sch") != sch
                or board.with_suffix(".kicad_pro") != root / entry["project"]
            ):
                raise ValueError("nonmatching_stems")
            stage = "version"
            if kicad("version", cwd=root) != "10.0.8":
                raise ValueError("engine")
            stage = "erc"
            flags = ("--format", "json", "--severity-all", "-o")
            kicad("sch", "erc", *flags, "scan.erc.json", sch.name, cwd=cwd)
            stage = "netlist"
            kicad(
                "sch",
                "export",
                "netlist",
                "--format",
                "kicadxml",
                "-o",
                "scan.xml",
                sch.name,
                cwd=cwd,
            )
            stage = "drc"
            kicad(
                "pcb",
                "drc",
                "--refill-zones",
                "--save-board",
                "--schematic-parity",
                *flags,
                "scan.drc.json",
                board.name,
                cwd=cwd,
            )
            stage = "reports"
            erc = parse((cwd / "scan.erc.json").read_bytes())
            drc = parse((cwd / "scan.drc.json").read_bytes())
            result["violations"] = evidence(erc, drc)
            result["saved_sha256"] = digest(board.read_bytes())
            stage = "connectivity"
            xml = (cwd / "scan.xml").read_bytes()
            if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
                raise ValueError("unsupported_xml")
            result["structure"] = circuit(ET.fromstring(xml), read_board(board))
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ET.ParseError,
        ArithmeticError,
    ):
        result["issue"] = stage
    return result


def main():
    data = parse(sys.stdin.buffer.read(2_000_000))
    print(canonical(scan(data["entry"], data["source"], Path("/project"))).decode(), end="")


if __name__ == "__main__":
    main()
