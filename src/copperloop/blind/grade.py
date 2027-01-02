"""Single-snapshot grading. Never execute, repair or replace submitted CAD."""

from collections import Counter
from xml.etree.ElementTree import ParseError

from ..assembly.schematic import write_libraries
from ..assembly.verify import BOM, PCB, SCH, _netlist, _pcb_netlist
from ..board import read_board
from ..design import physical
from ..design.contract import MAX_BYTES, decode
from ..design.grade import hashes
from ..functional import spice
from ..functional.fixture import InvalidArtifact
from ..functional.grade import engines, write_json
from . import ac, inventory, kit
from .workorder import PROTOCOL, check, digest


def snapshot(folder):
    if (
        folder.is_symlink()
        or not folder.is_dir()
        or {p.name for p in folder.iterdir()} != set(kit.FILES)
    ):
        raise InvalidArtifact("delivery_set")
    files = {}
    for name in kit.FILES:
        p = folder / name
        if p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1:
            raise InvalidArtifact("linked_artifact")
        limit = MAX_BYTES if name == "design.json" else 256 * 1024
        with p.open("rb") as f:
            files[name] = f.read(limit + 1)
        if len(files[name]) > limit:
            raise InvalidArtifact("artifact_size")
    return files


def connected(nets):
    counts = Counter(p for pins in (kit.PORTS | nets).values() for p in pins)
    seen = {"VIN"}
    for _ in nets:
        for pair in nets.values():
            if "GND" not in pair and seen.intersection(pair):
                seen.update(pair)
    return all(n >= 2 for n in counts.values()) and seen == counts.keys() - {"GND"}


def inspect(data, out):
    report = physical.reports(out)
    pcb, pins = _pcb_netlist(out / PCB)
    xml, other = _netlist(out / "net.xml")
    loc = kit.LOCATIONS | data["place"]
    expected = {
        ref: ("CL:" + ref[0] + "-" + pt[2], data["bom"].get(ref, "PORT")) for ref, pt in loc.items()
    }
    requested = {
        (ref, str(i)): net
        for ref, ends in (kit.PORTS | data["netlist"]).items()
        for i, net in enumerate(ends, 1)
    }
    # Include the third fixed connector in legacy geometry/mechanical readback.
    geo = physical._geometry(read_board(out / PCB), {**data, "place": loc})
    match = pcb == xml == expected and pins == other == requested
    nets = {r: [pins[r, "1"], pins[r, "2"]] for r in pcb if r not in kit.PORTS} if match else {}
    bom = {r: pcb[r][1] for r in nets}
    purchase = inventory.purchase(bom)
    gates = dict(
        erc=not report["erc"],
        drc=not (report["drc"] or report["opens"]),
        parity=not report["parity"],
        agreement=match,
        geometry=geo["outline"] and geo["placement"] and geo["copper"],
        mechanical=not geo["mechanical"],
        topology=match and 2 <= len(nets) <= 5 and connected(nets),
        procurement=match
        and purchase["within_budget"]
        and not purchase["shortage"]
        and (out / BOM).read_bytes() == inventory.export_bom(bom, data["place"]),
    )
    report.update(geometry=geo, purchase=purchase)
    return report, gates, nets, bom


def grade(task, source, out):
    check(task)
    out.mkdir(exist_ok=False, parents=True)
    record = dict(
        protocol=PROTOCOL,
        task=task["id"],
        kit=kit.bundle_id(task),
        status="runtime_error",
        passed=None,
    )
    try:
        files = snapshot(source)
        record["submitted"] = {k: digest(v) for k, v in files.items()}
        # The source is a bounded interchange witness, never sufficient by itself.
        raw = files["design.json"]
        expected = kit.artifacts(task["id"], raw)
        for name in (PCB, SCH, BOM):
            if expected[name] != files[name]:
                raise InvalidArtifact("inconsistent_" + name)
        data = decode(raw, stock=kit.VALUES)
        record["engines"] = engines()
        for name, content in files.items():
            (out / name).write_bytes(content)
        write_libraries(files[PCB], out)
        physical.execute(out)
        report, gates, nets, bom = inspect(data, out)
        record.update(physical=report, gates=gates)
        measurable = all(v for k, v in gates.items() if k != "procurement")
        electrical = ac.simulate(task, nets, bom, out) if measurable else None
        gates["behavior"] = electrical["passed"] if measurable else None
        status = (
            "physical_failure"
            if not measurable
            else "procurement_failure"
            if not gates["procurement"]
            else "electrical_failure"
            if not gates["behavior"]
            else "pass"
        )
        quality = dict(
            components=len(nets),
            unit_cents=report["purchase"]["unit_cents"],
            trace_mm=report["geometry"]["trace_mm"],
            worst_margin=electrical["worst_margin"] if measurable else None,
        )
        record.update(
            status=status, passed=status == "pass", electrical=electrical, quality=quality
        )
    except InvalidArtifact as exc:
        record.update(reason=str(exc), passed=False, status="invalid_artifact")
    except spice.SimulatorError as exc:
        record["reason"] = str(exc)
    except (
        ValueError,
        OSError,
        RuntimeError,
        ParseError,
        KeyError,
        IndexError,
        TypeError,
        ArithmeticError,
    ) as exc:
        record["reason"] = type(exc).__name__
    record["artifacts"] = hashes(out)
    write_json(out / "grade.json", record)
    return record
