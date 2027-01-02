"""Native ERC, parity, netlist, supply and transient checks on a bounded submission."""

import json
import xml.etree.ElementTree as ET
from collections import Counter
from hashlib import sha256
from pathlib import Path

from ..board import child, children, kicad, read_board
from ..functional import grade, spice
from ..functional.fixture import LIMIT, TOKEN, InvalidArtifact, extract
from ..real.dataset import error_counts
from .catalogue import parse_bom, violations
from .schematic import linked_board, schematic, write_project

PROTOCOL = "copperloop-delivery-2"
PCB = "submission.kicad_pcb"
SCH = "submission.kicad_sch"
BOM = "bom.csv"


def _files(folder):
    if not folder.is_dir() or folder.is_symlink():
        raise InvalidArtifact("submission_directory")
    for name in (PCB, SCH, BOM):
        p = folder / name
        if p.is_symlink() or not p.is_file():
            raise InvalidArtifact("missing_or_linked_" + name)
        with p.open("rb") as stream:
            data = stream.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise InvalidArtifact("size_limit")
        yield name, data


def _values(task, data, render):
    values = [v for v in TOKEN.findall(data) if v[:1].isdigit()]
    if len(values) != len(task.parts):
        raise InvalidArtifact("value_tokens")
    choices = {p.ref: v.decode("ascii") for p, v in zip(task.parts, values, strict=True)}
    try:
        original = render(task, choices)
    except ValueError as exc:
        raise InvalidArtifact("catalogue") from exc
    if data != original:
        raise InvalidArtifact("protected_content")
    return choices


def _netlist(path):
    """Read only the KiCad-generated XML. Every pin must appear exactly once."""
    root = ET.parse(path)
    parts = {}
    for device in root.findall("./components/comp"):
        ref = device.attrib["ref"]
        if ref in parts:
            raise ValueError("Repeated schematic reference")
        parts[ref] = device.findtext("footprint"), device.findtext("value")
    pins = {}
    for net in root.findall("./nets/net"):
        for node in net.findall("node"):
            key = (node.attrib["ref"], node.attrib["pin"])
            if key in pins:
                raise ValueError("Repeated schematic pin")
            pins[key] = net.attrib["name"]
    return parts, pins


def _pcb_netlist(board):
    parts, pins = {}, {}
    for fp in children(read_board(board), "footprint"):
        props = {r[1]: r[2] for r in children(fp, "property")}
        ref = props["Reference"]
        if ref in parts:
            raise ValueError("Repeated physical reference")
        parts[ref] = fp[1], props["Value"]
        for pad in children(fp, "pad"):
            key = (ref, pad[1])
            if key in pins:
                raise ValueError("Repeated physical pin")
            pins[key] = child(pad, "net")[1]
    return parts, pins


def _run(task, choices, order, out, report):
    write_project(task, out)
    kicad("sch", "erc", "--format", "json", "--severity-all", "-o", "erc.json", SCH, cwd=out)
    kicad("sch", "export", "netlist", "--format", "kicadxml", "-o", "net.xml", SCH, cwd=out)
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--schematic-parity",
        "--format",
        "json",
        "--severity-all",
        "-o",
        "drc.json",
        PCB,
        cwd=out,
    )
    erc = json.loads((out / "erc.json").read_bytes())
    drc = json.loads((out / "drc.json").read_bytes())
    items = [v for sheet in erc["sheets"] for v in sheet["violations"]]
    errors, opens = error_counts(drc)
    issues = drc["schematic_parity"]
    report["drc"] = dict(
        errors=errors, opens=opens, violations=dict(Counter(v["type"] for v in drc["violations"]))
    )
    report["erc"] = dict(Counter(v["type"] for v in items))
    report["parity"] = dict(Counter(v["type"] for v in issues))
    pcb, pcb_pins = _pcb_netlist(out / PCB)
    sch, sch_pins = _netlist(out / "net.xml")
    report["mismatched_references"] = sorted(
        ref for ref in pcb.keys() | sch.keys() if pcb.get(ref) != sch.get(ref)
    )
    report["mismatched_pins"] = sorted(
        f"{ref}.{pin}"
        for ref, pin in pcb_pins.keys() | sch_pins.keys()
        if pcb_pins.get((ref, pin)) != sch_pins.get((ref, pin))
    )
    report["purchase"] = violations(task, pcb, order)
    gates = dict(
        erc=bool(erc["sheets"]) and not items,
        drc=not (errors or opens or drc["violations"]),
        parity=not issues,
        netlist=pcb == sch and pcb_pins == sch_pins,
        bom=not report["purchase"]["issues"],
        behavior=None,
    )
    report["gates"] = gates
    if gates["drc"]:
        devices = extract(task, out / PCB, choices)
        electrical = grade.assess(task, spice.simulate(task, devices, out))
        report["electrical"] = electrical
        gates["behavior"] = electrical["passed"]
    report["passed"] = all(gates.values())
    report["status"] = "pass" if report["passed"] else "delivery_failure"


def verify(task, folder: Path, out: Path, *, versions=None):
    if out.resolve().is_relative_to(folder.resolve()):
        raise ValueError("Keep grading evidence outside the submission directory")
    out.mkdir(parents=True, exist_ok=False)
    report = dict(protocol=PROTOCOL, task=task.key, status="runtime_error", passed=None)
    try:
        data = dict(_files(folder))
        report["submitted_sha256"] = {name: sha256(raw).hexdigest() for name, raw in data.items()}
        choices = _values(task, data[PCB], linked_board)
        _values(task, data[SCH], schematic)
        try:
            order = parse_bom(data[BOM], task)
        except ValueError as exc:
            raise InvalidArtifact(str(exc)) from exc
        for name, raw in data.items():
            (out / name).write_bytes(raw)
        report["engines"] = versions or grade.engines()
        _run(task, choices, order, out, report)
    except InvalidArtifact as exc:
        report.update(status="invalid_artifact", passed=False, reason=str(exc))
    except spice.SimulatorError as exc:
        report["reason"] = str(exc)
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        ET.ParseError,
    ) as exc:
        report["reason"] = "kicad_timeout" if "timed out" in str(exc) else type(exc).__name__
    report["artifacts"] = {
        p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
    grade.write_json(out / "grade.json", report)
    return report
