"""Post-hoc, unscored measurement on the archived v0.7.27 thermostat ECOs."""

import json
from pathlib import Path

from shapely import MultiLineString, Point, box, get_parts, line_merge, union_all

from ..board import child, children, read_board
from ..eco.paired import stress
from ..eco.paired.orders import Proposal
from ..eco.paired.planner import measure
from ..eco.paired.protocols import TRANSVERSE, registry
from ..eco.paired.runner import export
from ..eco.runner import write
from ..planning.geometry import net, pads
from ..real.edit import fill
from ..trial import kicad_version
from .geometry import EPS, coordinates, coverage, reference, rings

# The two reworked point-to-point signals that terminate entirely on front SMD pads.
WINDOWS = {"/OPTO_A": (104, 122, 112, 132), "/K7R": (136, 128, 145, 137)}
GROUND_PINS = ((107.1, 124.5), (139, 134.5))


def lines(geom):
    return [
        coordinates(p.coords)
        for p in get_parts(geom)
        if p.geom_type == "LineString" and not p.is_empty
    ]


def sheet(root):
    copper = union_all([fill(z, "B.Cu") for z in children(root, "zone") if net(z) == "/GND"])
    vias = {
        tuple(child(v, "at")[1:])
        for v in children(root, "via")
        if net(v) == "/GND" and "B.Cu" in child(v, "layers")[1:]
    }
    plane = reference(copper, GROUND_PINS)
    if plane.is_empty or not set(GROUND_PINS) <= vias:
        raise ValueError("Expected one continuous back pour at both thermostat ground vias")
    return plane


def signal(root, name, plane, window):
    pieces = []
    if any(net(obj) == name for tag in ("via", "arc") for obj in children(root, tag)):
        raise ValueError("Expected a front-only signal with straight segments")
    for t in children(root, "segment"):
        if net(t) != name:
            continue
        if child(t, "layer")[1] != "F.Cu":
            raise ValueError("Unexpected signal layer")
        pieces.append([child(t, k)[1:] for k in ("start", "end")])
    path = line_merge(MultiLineString(pieces))
    lands = [
        (p, s)
        for fp in children(root, "footprint")
        for pad, _, p, s in pads(fp)
        if net(pad) == name
    ]
    if (
        len(lands) != 2
        or any(s != ["F.Cu"] for _, s in lands)
        or path.geom_type != "LineString"
        or not path.is_simple
    ):
        raise ValueError("Expected two SMD pads on a single path")
    a, b = (Point(path.coords[i]) for i in (0, -1))
    if any(p.covers(a) == p.covers(b) for p, _ in lands) or not box(*window).covers(path):
        raise ValueError("Expected an in-window route between both pads")
    mask = union_all([p for p, _ in lands])
    exposed = path.difference(mask)
    if exposed.length < EPS:
        raise ValueError("No trace outside signal pads")
    missing = exposed.difference(plane)
    return dict(
        path=coordinates(path.coords),
        pads=rings(mask),
        exposed=lines(exposed),
        gaps=lines(missing),
        length_mm=round(path.length, 6),
        full_gap_mm=coverage(path, plane)["missing_mm"],
        exposed_mm=round(exposed.length, 6),
        gap_mm=round(missing.length, 6),
        supported_pct=round(100 * (1 - missing.length / exposed.length), 4),
    )


def observe(root, plane):
    return {name: signal(root, name, plane, window) for name, window in WINDOWS.items()}


def transfer(archive, root, cache):
    source = json.loads(archive.read_bytes())
    orders = registry(TRANSVERSE)
    if source.get("protocol") != TRANSVERSE or set(source["cases"]) != set(orders):
        raise ValueError("Expected the complete v0.7.27 transverse archive")
    stress.audit(source, jobs=4)
    data = dict(
        kicad=kicad_version(),
        protocol="return-transfer-0.8.0",
        windows=WINDOWS,
        anchors=GROUND_PINS,
        cases={},
    )
    for key, order in orders.items():
        c = source["cases"][key]
        folder = root / key
        before, view = export(folder, order, cache)
        if view != c["view"]:
            raise ValueError("ECO input changed")
        original = read_board(before)
        plane = sheet(original)
        geometry = {
            name: rings(plane.intersection(box(*window))) for name, window in WINDOWS.items()
        }
        baseline = observe(original, plane)
        if not data["cases"]:
            data.update(reference=geometry, before=baseline)
        elif data["reference"] != geometry or data["before"] != baseline:
            raise ValueError("Expected the same source layout")
        proposals = {}
        for i, row in enumerate(c["rows"][1::2], 1):
            trial = row["attempts"][-1]
            if not trial["grade"] or not trial["grade"]["passed"]:
                raise ValueError("Expected a passing archived decision")
            p = Proposal.model_validate(trial["proposal"])
            code = p.model_dump_json()
            if code not in proposals:
                out = folder / f"p{i:02d}"
                if measure(original, before, order, out, p) != trial:
                    raise ValueError("Changed ECO decision or physical result")
                after = read_board(out / "after.kicad_pcb")
                if not sheet(after).equals(plane):
                    raise ValueError("Reference changed across ECOs")
                proposals[code] = dict(
                    indices=[],
                    proposal=trial["proposal"],
                    score=trial["grade"]["score"],
                    signals=observe(after, plane),
                )
            proposals[code]["indices"].append(i)
        data["cases"][key] = list(proposals.values())
        print(key, len(proposals), "distinct ECO decisions reproduced", flush=True)
    write(root / "transfer.json", data)
    render(root, data)


def render(root, data):
    template = Path(__file__).with_name("transfer.html").read_text(encoding="utf-8")
    content = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    path = root / "index.html"
    path.write_text(template.replace("__TRANSFER__", content), encoding="utf-8")
    print(path.as_uri())
