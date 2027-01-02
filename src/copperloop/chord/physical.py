"""Infer the switch graph from copper and the six header pins after native save."""

from collections import defaultdict

from sexpdata import loads

from ..blind.workorder import canonical, digest
from ..board import child, children
from ..transferlab import readback
from ..transferlab.contract import need
from . import assembly, build, decoder


def grid(x, y):
    def axis(v, origin):
        g = round((v - origin) / 1.27)
        need(abs((v - origin) - g * 1.27) < 1e-7, "grid_coordinate")
        return g

    return [axis(x, 65), axis(y, 53)]


def routes(pcb):
    tracks = []
    vias = []
    for obj in children(pcb, "segment"):
        need(child(obj, "width")[1] == 0.3, "trace_width")
        tracks.append(
            [
                child(obj, "net")[1].removeprefix("/"),
                child(obj, "layer")[1],
                *grid(*child(obj, "start")[1:]),
                *grid(*child(obj, "end")[1:]),
            ]
        )
    for obj in children(pcb, "via"):
        need(
            child(obj, "size")[1] == 0.8
            and child(obj, "drill")[1] == 0.4
            and child(obj, "layers")[1:] == ["F.Cu", "B.Cu"],
            "via_lands",
        )
        vias.append([child(obj, "net")[1].removeprefix("/"), *grid(*child(obj, "at")[1:])])
    need(not any(children(pcb, k) for k in ("zone", "arc", "group")), "unsupported_copper")
    return dict(tracks=tracks, vias=vias)


def copper(board):
    """The geometric solver never gets track net names, pad net names or net IDs."""
    from . import contact

    pads = []
    declared = {}
    components = {}
    for fp in children(board, "footprint"):
        props = {k[1]: k[2] for k in children(fp, "property")}
        ref = props["Reference"]
        x, y = child(fp, "at")[1:3]
        need(
            child(fp, "layer")[1] == "F.Cu" and len(child(fp, "at")) == 3 and ref not in components,
            "placement",
        )
        components[ref] = dict(value=props["Value"], footprint=fp[1])
        for pad in children(fp, "pad"):
            need(
                str(pad[2]) == "thru_hole"
                and str(pad[3]) == "circle"
                and child(pad, "size")[1:] == [1.8, 1.8]
                and child(pad, "drill")[1:] == [0.9]
                and child(pad, "layers")[1:] == ["*.Cu", "*.Mask"],
                "pad_lands",
            )
            name = str(pad[1])
            dx, dy = child(pad, "at")[1:3]
            point = grid(x + dx, y + dy)
            pads.append([ref, name, *point])
            need((ref, name) not in declared, "duplicate_pad")
            declared[ref, name] = child(pad, "net")[1]
    wires = routes(board)
    observation = dict(
        pads=sorted(pads),
        tracks=sorted(k[1:] for k in wires["tracks"]),
        vias=sorted(k[1:] for k in wires["vias"]),
    )
    evidence = contact.analyze(**observation)
    return declared, components, observation, evidence


def separate(evidence):
    """Every row and column has exactly one header pin. Identify cathodes by pad number."""
    node = {}
    for i, group in enumerate(evidence["groups"]):
        for ref, pin in group:
            need((ref, pin) not in node, "duplicate_contact")
            node[ref, pin] = i
    ports = [node["J1", str(n)] for n in range(1, 7)]
    need(len(set(ports)) == 6, "port_short")
    slots = []
    diodes = []
    used = set()
    for k in range(9):
        sw = f"SW{k + 1}"
        diode = f"D{k + 1}"
        row = node[sw, "1"]
        tip = node[sw, "2"]
        used.update(((sw, "1"), (sw, "2")))
        direction = 0
        if (diode, "1") in node:
            first, second = node[diode, "1"], node[diode, "2"]
            need(tip not in ports and first != second and tip in (first, second), "diode_path")
            used.update(((diode, "1"), (diode, "2")))
            direction = 1 if first == tip else -1
            tip = second if first == tip else first
        need(row in ports[:3] and tip in ports[3:], "switch_path")
        slots.append(3 * ports[:3].index(row) + ports[3:].index(tip))
        diodes.append(direction)
    need(
        len(node) == len(used) + 6
        and sorted(slots) == list(range(9))
        and sum(map(abs, diodes)) <= 2,
        "matrix",
    )
    return slots, diodes


def audit_observation(slots, diodes, wires, observation, evidence):
    from . import contact

    pins, values, loc, nets = assembly.plan(slots, diodes)
    expected = []
    for ref in pins:
        x, y = loc[ref]
        for n, offset in enumerate(assembly.SPANS[assembly.LANDS[values[ref]]], 1):
            expected.append([ref, str(n), x + offset, y])
    need(observation["pads"] == sorted(expected), "mechanical")
    need(
        canonical(contact.analyze(**observation)) == canonical(evidence)
        and separate(evidence) == (slots, diodes),
        "continuity",
    )
    # Recompute from the original routing too, even if KiCad splits/reorders segments.
    assembly.validate(wires, nets)
    prior = contact.analyze(
        observation["pads"],
        [row[1:] for row in wires["tracks"]],
        [row[1:] for row in wires["vias"]],
    )
    need(canonical(evidence) == canonical(prior), "changed_copper")


def inspect(files, root):
    rec, xml, pcb = readback.native(build.base(), files, root)
    result = dict(engine=rec)
    if any(sum(row.values()) for row in rec["violations"].values()):
        return dict(result, issue="diagnostics")
    try:
        declared, components, observation, evidence = copper(pcb)
        pins = readback.terminals(xml)
        need(pins == declared, "pad_labels")
        groups = defaultdict(list)
        for (ref, n), net in declared.items():
            groups[net].append([ref, n])
        need(sorted(sorted(g) for g in groups.values()) == evidence["groups"], "copper_vs_netlist")
        need(
            components
            == {
                ref: {k: r[k] for k in ("value", "footprint")}
                for ref, r in readback.read_parts(xml).items()
            },
            "parts",
        )
        slots, diodes = separate(evidence)
        wires = routes(loads(files[assembly.PATHS["pcb"]].decode("ascii")))
        audit_observation(slots, diodes, wires, observation, evidence)
        expected = assembly.emit(slots, diodes, wires)
        # Profile restricts metadata, drill sizes, geometry primitives and project rules.
        need({k: v for k, v in files.items() if k != decoder.FILE} == expected, "project_profile")
        result.update(
            slots=slots,
            diodes=diodes,
            observation=observation,
            geometry=evidence,
            wires=wires,
            terminal_groups=digest(canonical(evidence["groups"])),
        )
    except (ValueError, TypeError, KeyError, IndexError) as e:
        result["issue"] = str(e) if str(e).isidentifier() else "profile"
    return result
