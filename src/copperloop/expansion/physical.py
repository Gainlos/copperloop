"""A bounded addition, with whole-project readback and preservation of D05."""

import csv
import math
from collections import Counter
from hashlib import sha256
from itertools import pairwise

from sexpdata import dumps

from ..assembly.schematic import draw_schematic, write_libraries
from ..assembly.verify import PCB, SCH, _netlist, _pcb_netlist
from ..board import read_board
from ..design import physical as native
from ..design import render
from ..design.contract import LOCATIONS, NETS, PORTS, decode, validate
from ..functional.fixture import InvalidArtifact, _id
from ..stress.brief import STRESS
from ..suite.pack import digest, require
from . import spec

BUDGET = 80
STOCK = {"R": spec.STOCK_R, "C": spec.STOCK_C}


def validate_patch(data):
    if not data:
        return data
    nets = data["netlist"]
    if (
        set(nets) != {"R3", "C3"}
        or nets["R3"][0] not in spec.TAPS
        or nets["R3"][1] != "B"
        or nets["C3"] != ["B", "GND"]
    ):
        raise InvalidArtifact("accessory_topology")
    allowed = {nets["R3"][0], "B", "GND"}
    if any(line["net"] not in allowed for line in data["tracks"]):
        raise InvalidArtifact("unrelated_copper")
    return data


def parse(raw):
    if not raw or len(raw) > 32768:
        raise InvalidArtifact("patch_size")
    if raw.strip() == b"{}":
        return {}
    return validate_patch(decode(raw, stock=STOCK))


def read_patch(path):
    if not path.is_file() or path.is_symlink():
        raise InvalidArtifact("missing_or_linked_patch")
    with path.open("rb") as stream:
        raw = stream.read(32769)
    return parse(raw), sha256(raw).hexdigest()


def design(patch):
    original = spec.base()
    if not patch:
        return original
    validate_patch(validate(patch, stock=STOCK))
    return dict(
        netlist=original["netlist"] | patch["netlist"] | {"J3": ["B", "GND"]},
        bom=original["bom"] | patch["bom"],
        place=original["place"] | patch["place"] | {"J3": spec.J3},
        tracks=original["tracks"] + patch["tracks"],
    )


def create(patch, out):
    if not patch:
        return render.create(STRESS, spec.base(), out)
    data = design(patch)
    pcb, _ = render.compile_design(STRESS, spec.base())
    props = LOCATIONS | data["place"]
    packages = {r: r[0] + "-" + p[2] for r, p in props.items()}
    nets = PORTS | data["netlist"]
    devices = [
        (r, data["bom"].get(r, "PORT"), *nets[r])
        for r in (*PORTS, *sorted(spec.base()["netlist"]), "R3", "C3", "J3")
    ]
    extra = []
    for r, value, a, b in devices[-3:]:
        extra.append(render._footprint(r, value, packages[r], props[r], (a, b)))
    for i, line in enumerate(patch["tracks"]):
        for j, (a, b) in enumerate(pairwise(line["points"])):
            extra.append(
                f"(segment (start {render.xy(a)}) (end {render.xy(b)}) (width {render.WIDTH}) "
                f'(layer "{line["layer"]}") (net {NETS.index(line["net"]) + 1}) {_id(f"aux/{i}/{j}")})'
            )
    joined = pcb.rstrip()[:-1] + ("\n".join(extra) + "\n)\n").encode()
    (out / PCB).write_bytes(joined)
    (out / SCH).write_bytes(draw_schematic(STRESS.key, devices, packages))
    labels = data["bom"] | {"J3": "PORT"}
    with (out / "bom.csv").open("x", encoding="ascii", newline="") as stream:
        csv.writer(stream).writerows([["reference", "stock_label"], *sorted(labels.items())])
    write_libraries(joined, out)


def identify(folder):
    root = read_board(folder / PCB)
    records = Counter(sha256(dumps(obj).encode()).hexdigest() for obj in root[1:])
    rules = sha256((folder / "submission.kicad_pro").read_bytes()).hexdigest()
    values, pins = _netlist(folder / "net.xml")
    return dict(objects=dict(records), rules=rules, values=values, pins=pins)


def signature(before):
    return digest(
        dict(
            objects=before["objects"],
            rules=before["rules"],
            values=before["values"],
            pins=sorted(before["pins"].items()),
        )
    )


def original(folder, *, replay=False):
    if not replay:
        folder.mkdir()
        create({}, folder)
        native.execute(folder)
    result, _ = native.inspect(STRESS, spec.base(), folder)
    require(all(native.gates(result).values()), "Original D05 failed verification")
    return identify(folder)


def inspect(patch, out, before):
    data = design(patch)
    board = out / PCB
    after = identify(out)
    keep = (
        all(after["objects"].get(k, 0) >= v for k, v in before["objects"].items())
        and after["rules"] == before["rules"]
    )
    keep &= all(before[group].items() <= after[group].items() for group in ("values", "pins"))
    parts, pins = _pcb_netlist(board)
    expected = {
        r: ("CL:" + r[0] + "-" + p[2], data["bom"].get(r, "PORT"))
        for r, p in (LOCATIONS | data["place"]).items()
    }
    intended = {
        (r, str(i)): n
        for r, pair in (PORTS | data["netlist"]).items()
        for i, n in enumerate(pair, 1)
    }
    observed = parts == expected == after["values"] and intended == pins == after["pins"]
    geometry = native._geometry(read_board(board), data)
    with (out / "bom.csv").open(encoding="ascii", newline="") as stream:
        bill = list(csv.reader(stream))
    want = data["bom"] | ({"J3": "PORT"} if patch else {})
    exact = bill == [["reference", "stock_label"], *[list(v) for v in sorted(want.items())]]
    checks = native.reports(out)
    old_length = sum(
        math.dist(a, b) for line in spec.base()["tracks"] for a, b in pairwise(line["points"])
    )
    added = round(geometry["trace_mm"] - old_length * spec.GRID, 6)
    gates = dict(
        added=bool(patch),
        preserved=keep,
        erc=not checks["erc"],
        drc=not (checks["drc"] or checks["opens"]),
        parity=not checks["parity"],
        netlist=observed,
        mechanical=not geometry["mechanical"],
        geometry=all(geometry[k] for k in ("placement", "outline", "copper")) and added <= BUDGET,
        manifest=exact,
    )
    devices = (
        {r: [parts[r][1], pins[r, "1"], pins[r, "2"]] for r in data["bom"]} if observed else {}
    )
    return dict(
        report=checks,
        gates=gates,
        geometry=geometry,
        added_mm=added,
        devices=devices,
        before_sha256=signature(before),
        saved_sha256=sha256(board.read_bytes()).hexdigest(),
    )
