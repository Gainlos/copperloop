"""Blind admission by native DRC and geometry only. No model, prompt or policy imports."""

from itertools import pairwise
from math import ceil

from shapely import LineString, Point, box, get_parts, union_all

from ..board import child, children, refill
from ..planning.geometry import net, pads
from ..real.dataset import error_counts
from ..real.edit import fill
from ..real.sources import copy_rules
from .board import bind, evaluate, path_for, submit, tracks, write_route
from .registry import normalized, source_files, with_opening


def grounds(root):
    for name in sorted({net(z) for z in children(root, "zone") if net(z).upper().endswith("GND")}):
        polygons = union_all([fill(z, "B.Cu") for z in children(root, "zone") if net(z) == name])
        contacts = [child(v, "at")[1:3] for v in children(root, "via") if net(v) == name]
        contacts.extend(
            list(xy)
            for fp in children(root, "footprint")
            for p, xy, _, sides in pads(fp)
            if len(sides) == 2 and net(p) == name
        )
        for plane in sorted(get_parts(polygons), key=lambda p: -p.area):
            anchors = sorted({tuple(pt) for pt in contacts if plane.covers(Point(pt))})
            if len(anchors) >= 2:
                yield name, [list(anchors[0]), list(anchors[-1])], plane


def signals(root):
    lands = {}
    for fp in children(root, "footprint"):
        for p, xy, geom, sides in pads(fp):
            lands.setdefault(net(p), []).append((xy, geom, sides))
    exclude = {net(o) for k in ("arc", "via", "zone") for o in children(root, k)}
    for name, pair in sorted(lands.items()):
        if (
            not name
            or name in exclude
            or len(pair) != 2
            or any(sides != ["F.Cu"] for _, _, sides in pair)
        ):
            continue
        ts = tracks(root, name)
        if not 1 <= len(ts) <= 9 or any(child(t, "layer")[1] != "F.Cu" for t in ts):
            continue
        widths = {child(t, "width")[1] for t in ts}
        if len(widths) != 1:
            continue
        line = path_for(root, name)
        if line is None or not 1.5 <= line.length <= 14:
            continue
        pts = [list(x) for x in line.coords]
        if set(map(tuple, [pts[0], pts[-1]])) != {t[0] for t in pair}:
            continue
        if not all(
            min(abs(x - u), abs(y - v)) < 1e-6 or abs(abs(x - u) - abs(y - v)) < 1e-6
            for (x, y), (u, v) in pairwise(pts)
        ):
            continue
        yield name, widths.pop(), line, union_all([t[1] for t in pair]), pts


def disturbed(pts):
    """Insert a small rectangular excursion into the original horizontal or vertical run."""
    for i, ((x, y), (u, v)) in enumerate(pairwise(pts)):
        dx, dy = u - x, v - y
        sx, sy = (int(q > 0) - int(q < 0) for q in (dx, dy))
        for radius in (0.5, 0.75, 1.0, 0.375, 1.25, 1.5, 2.0, 0.25):
            if max(abs(dx), abs(dy)) <= 2 * radius:
                continue
            for sign in (1, -1):
                ox, oy = -sign * sy * radius, sign * sx * radius
                a = [round(x + ox + sx * radius, 6), round(y + oy + sy * radius, 6)]
                b = [round(u + ox - sx * radius, 6), round(v + oy - sy * radius, 6)]
                candidate = [*pts[: i + 1], a, b, *pts[i + 1 :]]
                if LineString(candidate).is_simple:
                    yield candidate
        if x != u and y != v:
            continue
        for d in (0.5, -0.5, 1, -1, 1.5, -1.5, 2, -2, 0.25, -0.25):
            dx, dy = (d, 0) if x == u else (0, d)
            new = [
                *pts[: i + 1],
                [round(x + dx, 6), round(y + dy, 6)],
                [round(u + dx, 6), round(v + dy, 6)],
                *pts[i + 1 :],
            ]
            if LineString(new).is_simple and len(set(map(tuple, new))) == len(new):
                yield new


def admit(project, source, key, folder, cache, *, engineered=False):
    before, root = normalized(source_files(project, source, cache), folder)
    if [layer[1] for layer in child(root, "layers")[1:] if str(layer[1]).endswith(".Cu")] != [
        "F.Cu",
        "B.Cu",
    ]:
        raise ValueError("Expected two copper layers")
    n = 0
    for ground, anchors, plane in grounds(root):
        for signal, width, line, mask, pts in signals(root):
            exposed = line.difference(mask)
            if exposed.length < 0.4 or exposed.difference(plane).length > 0.05:
                continue
            window = [round(v, 6) for v in box(*line.bounds).buffer(2.25).bounds]
            spec = dict(
                task=key,
                project=project,
                split="holdout",
                signal=signal,
                ground=ground,
                anchors=anchors,
                ends=[pts[0], pts[-1]],
                width_mm=width,
                window=window,
                gap_limit_mm=0.1,
                length_limit_mm=ceil((line.length + 4.5) * 10) / 10,
                fixtures=[],
            )
            for changed in disturbed(pts):
                opening = None
                exposed_change = LineString(changed).difference(mask)
                if engineered:
                    away = exposed_change.difference(line.buffer(0.45))
                    if away.length < 0.5:
                        continue
                    pt = away.interpolate(0.5, normalized=True)
                    opening = [round(q, 6) for q in pt.buffer(0.24).bounds]
                    if (
                        not plane.contains(box(*opening))
                        or exposed_change.intersection(box(*opening)).length < 0.35
                    ):
                        continue
                elif exposed_change.difference(plane).length < 0.3:
                    continue
                n += 1
                if n > 32:
                    return None
                out = folder / f"try{n}"
                out.mkdir()
                path = out / "start.kicad_pcb"
                write_route(with_opening(root, spec, opening), spec, changed, path)
                copy_rules(before, path)
                if error_counts(refill(path)) != (0, 0):
                    continue
                board = bind(spec, path)
                noop = evaluate(board, path, out / "noop")
                if noop["outcome"] != "projection":
                    continue
                witness = submit(board, pts[1:-1], out / "witness")
                if witness["passed"]:
                    record = dict(spec=spec, source=source, start=changed, opening=opening)
                    return record, dict(failed_start=noop, passing_witness=witness)
    return None
