"""Semantic readback of the fixed four-layer dock. No CAD or solver calls.

The copper projection guards this exact revision, not equivalent reroutings.
It excludes UUIDs and cached fills. Fresh clearance and connectivity checks
belong to the separate native engine.
"""

import csv
import io
import json
from decimal import Decimal
from hashlib import sha256

import sexpdata as sx

_FILES = {
    "dock.kicad_pcb",
    "dock.kicad_sch",
    "Dock.kicad_sym",
    "sym-lib-table",
    "host.json",
    "bom.csv",
}
# Locked from the authored KiCad 9 layout, after independent pin review.
_COPPER = "8e20eb7c1da63951021dcddd9e0bbe1c30f093b7bb1d063ca98fddd8dc0b5ceb"
_META = {"version", "generator", "generator_version", "general", "paper", "layers", "setup"}
_BASE = _META | {"net", "footprint", "gr_rect", "embedded_fonts"}
# Pin order on the actual packages. An underscore means a dedicated NC net.
_PARTS = {
    "J1": ("TSW-102-07-G-S", "VIN GND"),
    "J2": ("TSW-102-07-G-S", "VOUT SENSE"),
    "J3": ("TSW-103-07-G-S", "SDA SCL GND"),
    "U1": ("TLV75533PDBVR", "VIN GND VIN _ VOUT"),
    "U2": ("ADS1015IDGSR", "GND _ GND SENSE GND _ _ VOUT SDA SCL"),
    "R1": ("WSL0805R2000FEA", "SENSE GND"),
    "R2": ("1206W4F4701T5E", "SDA VOUT"),
    "R3": ("1206W4F4701T5E", "SCL VOUT"),
    "C1": ("CL31A226KPHNNNE", "VIN GND"),
    **{k: ("CL31A226KPHNNNE", "VOUT GND") for k in ("C2", "C3", "C4")},
    "C5": ("CL10A105KO8NNNC", "VOUT GND"),
}
_ROLES = {"U1": "VIN GND EN NC VOUT", "U2": "ADDR ALERT/RDY GND AIN0 AIN1 AIN2 AIN3 VDD SDA SCL"}
_PORTS = {
    "j1": [[5000, 10730], [5000, 13270]],
    "j2": [[45000, 10730], [45000, 13270]],
    "j3": [[19500, 15160], [19500, 17700], [19500, 20240]],
}


def _need(ok, issue):
    if not ok:
        raise ValueError(issue)


def _unique(pairs):
    out = {}
    for key, value in pairs:
        _need(key not in out, "duplicate_field")
        out[key] = value
    return out


def _many(obj, key):
    return [v for v in obj if isinstance(v, list) and str(v[0]) == key]


def _one(obj, key):
    (field,) = _many(obj, key)
    return field[1:]


def _um(number):
    scaled = Decimal(str(number)) * 1000
    _need(scaled == int(scaled), "submicron")
    return int(scaled)


def _host(data):
    cfg = json.loads(data, object_pairs_hook=_unique)
    # U2.1 grounded, differential AIN0 minus AIN1, PGA=101, continuous
    # conversion, DR=110, comparator off. R1's ordering code denotes 200 mΩ.
    expected = dict(address=0x48, config=0x0AC3, shunt_ohm=0.2, polarity=1, bits=12, fs_V=0.256)
    _need(
        type(cfg) is dict
        and cfg.keys() == expected.keys()
        and all(type(cfg[k]) is type(v) and cfg[k] == v for k, v in expected.items()),
        "host_registers",
    )
    scale = _um(cfg["fs_V"])
    shunt = _um(cfg["shunt_ohm"])
    lsb = scale * 1000 // (1 << (cfg["bits"] - 1))
    return dict(
        address=cfg["address"],
        config=cfg["config"],
        bits=cfg["bits"],
        mux="ain0-ain1",
        polarity=cfg["polarity"],
        fs_mv=scale,
        shunt_mohm=shunt,
        lsb_uv=lsb,
        lsb_ua=lsb * 1000 // shunt,
    )


def _stack(pcb):
    edge = _one(pcb, "gr_rect")
    _need(
        _one(edge, "layer") == ["Edge.Cuts"]
        and _one(edge, "start") == [80, 70]
        and _one(edge, "end") == [130, 94]
        and str(_one(edge, "fill")[0]) == "no",
        "outline",
    )
    copper = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    _need(
        [row[1] for row in _one(pcb, "layers") if row[1].endswith(".Cu")] == copper, "copper_layers"
    )
    rows = _many(_one(_one(pcb, "setup"), "stackup"), "layer")
    _need(
        [r[1] for r in rows[::2]] == copper
        and [r[1] for r in rows[1::2]] == ["dielectric 1", "dielectric 2", "dielectric 3"],
        "stack_order",
    )
    _need(
        [_one(r, "type")[0] for r in rows]
        == ["copper", "prepreg", "copper", "core", "copper", "prepreg", "copper"]
        and all(_one(r, "material") == ["FR4"] for r in rows[1::2]),
        "stack_type",
    )
    stack = [_um(_one(r, "thickness")[0]) for r in rows]
    _need(
        stack == [35, 200, 18, 1094, 18, 200, 35]
        and sum(stack) == _um(_one(_one(pcb, "general"), "thickness")[0]),
        "stack_thickness",
    )
    return stack


def _shape(obj):
    # Project only geometry. Numeric net IDs may change when labels are reordered.
    return sx.dumps(
        [
            v
            for v in obj
            if not isinstance(v, list) or str(v[0]) not in {"uuid", "net", "filled_polygon"}
        ]
    )


def _devices(pcb, nets, projection):
    parts, ports, attached = {}, {}, set()
    for fp in _many(pcb, "footprint"):
        props = _unique((r[1], r[2]) for r in _many(fp, "property"))
        ref = props["Reference"]
        _need(ref in _PARTS and ref not in parts, "component_set")
        value, pattern = _PARTS[ref]
        _need(
            props["Value"] == value and props.get("MPN") == value,
            "mpn",
        )
        _need(_one(fp, "layer") == ["F.Cu"] and not _many(fp, "zone"), "mount_side")
        for item in fp[2:]:
            if str(item[0]).startswith("fp_") or str(item[0]) == "property":
                _need(
                    all(x[1] in ("F.SilkS", "F.Fab", "F.CrtYd") for x in _many(item, "layer")),
                    "copper_graphic",
                )
        header = ref.startswith("J")
        _need(list(map(str, _one(fp, "attr"))) == ["through_hole" if header else "smd"], "assembly")
        pins = pattern.split()
        pads = _unique((p[1], p) for p in _many(fp, "pad"))
        _need(pads.keys() == {str(n + 1) for n in range(len(pins))}, "pad_numbers")
        roles = (
            _ROLES[ref].split()
            if ref in _ROLES
            else [("CONTACT_" if header else "T") + str(i + 1) for i in range(len(pins))]
        )
        position = _one(fp, "at")
        parts[ref.lower()] = []
        for i, (role, net) in enumerate(zip(roles, pins, strict=True), 1):
            pad = pads[str(i)]
            _need(_one(pad, "pinfunction") == [role], "pin_function")
            if net == "_":
                clean = role.replace("/", "{slash}")
                net = f"unconnected-({ref}-{clean}-Pad{i})"
            code, name = _one(pad, "net")
            _need(type(code) is int and nets[code] == name == net, "physical_pin")
            attached.add(code)
            parts[ref.lower()].append(name if pins[i - 1] != "_" else None)
            projection.append((ref, fp[1], sx.dumps(position), _shape(pad)))
            if header:
                dx, dy = _one(pad, "at")
                x, y = position
                ports.setdefault(ref.lower(), []).append(
                    [_um(x) + _um(dx) - 80000, _um(y) + _um(dy) - 70000]
                )
    _need(ports == _PORTS and len(parts) == len(_PARTS), "contact_positions")
    _need(
        set(nets) == attached | {0} and nets[0] == "" and len(set(nets.values())) == len(nets),
        "nets",
    )
    return parts, ports


def _copper(pcb, nets, projection):
    for obj in pcb[1:]:
        if str(obj[0]) in ("segment", "via", "zone"):
            (code,) = _one(obj, "net")
            projection.append((str(obj[0]), nets[code], _shape(obj)))
        elif str(obj[0]) == "gr_text":
            _need(_one(obj, "layer") == ["F.SilkS"], "copper_text")
        else:
            _need(str(obj[0]) in _BASE, "board_object")
    return sha256(json.dumps(sorted(projection), separators=(",", ":")).encode()).hexdigest()


def audit(files: dict[str, bytes]) -> dict:
    """Read the final author's native PCB, procurement sheet and receiver settings."""
    try:
        _need(
            type(files) is dict
            and files.keys() == _FILES | {"dock.kicad_pro"}
            and all(type(v) is bytes and v for v in files.values()),
            "delivery",
        )
        host = _host(files["host.json"])
        head, *rows = csv.reader(io.StringIO(files["bom.csv"].decode("utf-8")), strict=True)
        _need(
            head == ["Reference", "MPN", "Quantity"]
            and _unique((r, (v, n)) for r, v, n in rows)
            == {k: (m, "1") for k, (m, _) in _PARTS.items()},
            "bom",
        )
        pcb = sx.loads(files["dock.kicad_pcb"].decode("utf-8"))
        _need(str(pcb[0]) == "kicad_pcb" and _one(pcb, "version") == [20241229], "pcb_format")
        stack = _stack(pcb)
        nets = _unique((code, name) for _, code, name in _many(pcb, "net"))
        _need(all(type(k) is int and k >= 0 for k in nets), "net_table")
        geometry = []
        pins, ports = _devices(pcb, nets, geometry)
        stamp = _copper(pcb, nets, geometry)
        _need(stamp == _COPPER, "copper_revision")
        return dict(
            passed=True,
            parts=len(pins),
            pins=pins,
            contacts_um=ports,
            stack_um=stack,
            size_um=[50000, 24000],
            thickness_um=sum(stack),
            adc=host,
            copper_sha256=stamp,
            segments=len(_many(pcb, "segment")),
            vias=len(_many(pcb, "via")),
        )
    except ValueError:
        raise
    except Exception:
        raise ValueError("malformed_delivery") from None
