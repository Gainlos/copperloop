"""Move front footprints on the normalized STM32 board and read back the saved geometry."""

from collections import Counter
from copy import deepcopy

from sexpdata import dumps
from shapely import LineString, box, get_parts, polygonize, union_all
from shapely.affinity import rotate, translate

from ..board import child, children, read_board, refill
from ..planning.geometry import net, pads, perimeter
from ..real.dataset import error_counts
from ..real.edit import prepare
from ..routing.board import stabilize_import
from .dataset import Plan, Pose


def ref(fp):
    return next(p[2] for p in children(fp, "property") if p[1] == "Reference")


def footprint(root, name):
    matches = [fp for fp in children(root, "footprint") if ref(fp) == name]
    if len(matches) != 1 or child(matches[0], "layer")[1] != "F.Cu":
        raise ValueError(f"Expected a unique front footprint for {name}")
    return matches[0]


def pose(fp):
    at = child(fp, "at")
    return Pose(ref=ref(fp), x=at[1], y=at[2], angle=at[3] % 360 if len(at) > 3 else 0)


def current(root, task):
    return Plan(placements=[pose(footprint(root, n)) for n in task.refs])


def move(root, task, plan):
    """Replace just the movable footprints. KiCad stores pad angles in board coordinates."""
    plan.check(task)
    out = root.copy()
    for p in plan.placements:
        old = footprint(root, p.ref)
        fp = deepcopy(old)
        delta = p.angle - pose(old).angle
        rot = -90 if p.angle == 270 else p.angle
        child(fp, "at")[1:] = [int(v) if v.is_integer() else v for v in (p.x, p.y)] + (
            [rot] if rot else []
        )
        for pad in children(fp, "pad"):
            at = child(pad, "at")
            angle = ((at[3] if len(at) > 3 else 0) + delta) % 360
            at[3:] = [angle] if angle else []
        out[out.index(old)] = fp
    return out


def same_board(expected, actual):
    """Include UUIDs, local pad geometry, all fixed poses, net assignments and settings."""

    def key(o):
        if str(o[0]) == "footprint":
            return (o[1], tuple(sorted(map(dumps, o[2:]))))
        return dumps(o)

    return Counter(map(key, expected[1:])) == Counter(map(key, actual[1:]))


def save(root, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(dumps(root) + "\n")
    drc = refill(path)
    return read_board(path), drc


def prepare_board(folder, cache):
    prepare(folder, "stm32", cache)
    path = folder / "before.kicad_pcb"
    if error_counts(stabilize_import(path)) != (0, 0):
        raise ValueError("Expected clean, connected original board")
    root = read_board(path)
    blank = [root[0], *(o for o in root[1:] if str(o[0]) not in ("segment", "via", "zone", "arc"))]
    saved, drc = save(blank, folder / "unrouted.kicad_pcb")
    errors, opens = error_counts(drc)
    if errors or not opens or not same_board(blank, saved):
        raise ValueError("Unexpected pre-routing board")
    return saved, opens


def courtyard(fp):
    """Use exact closed F.CrtYd linework on this board, else the front pad envelope."""
    lines = [
        LineString([child(line, k)[1:] for k in ("start", "end")])
        for line in children(fp, "fp_line")
        if child(line, "layer")[1] == "F.CrtYd"
    ]
    if not lines:
        return union_all([g for _, _, g, sides in pads(fp) if "F.Cu" in sides]).envelope
    shape = union_all(polygonize(get_parts(union_all(lines))))
    if shape.geom_type != "Polygon" or shape.is_empty or not shape.is_valid:
        raise ValueError(f"Invalid courtyard for {ref(fp)}")
    x, y, *angle = child(fp, "at")[1:]
    return translate(rotate(shape, -angle[0] if angle else 0, origin=(0, 0)), x, y)


def parts(root):
    for fp in children(root, "footprint"):
        shape = courtyard(fp)
        if not shape.is_empty:
            yield ref(fp), shape


def pins(root):
    return {
        f"{ref(fp)}.{pad[1]}": (xy, net(pad))
        for fp in children(root, "footprint")
        for pad, xy, _, _ in pads(fp)
    }


def placement_checks(root, task):
    area = box(*task.window)
    outline = perimeter(root)
    bodies = list(parts(root))
    overlaps = []
    outside = []
    edge = []
    for name, geom in bodies:
        if name not in task.refs:
            continue
        if not area.covers(geom):
            outside.append(name)
        if not outline.covers(geom) or outline.boundary.distance(geom) < 0.5:
            edge.append(name)
        for other, shape in bodies:
            if (
                name != other
                and (other not in task.refs or name < other)
                and geom.intersection(shape).area > 1e-9
            ):
                overlaps.append([name, other])
    return dict(overlaps=overlaps, outside=outside, edge=edge)
