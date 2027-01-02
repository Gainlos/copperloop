"""Compute short connections before the long rails, then stitch the ground returns."""

import math
from collections import defaultdict

import sexpdata as sx

from ..hubeco import layout as l
from ..hubeco import traces
from ..leverboard.build import Dual
from ..transferlab.contract import need


def groups(parts):
    result = defaultdict(list)
    for ref, part in sorted(parts.items()):
        for n, name in enumerate(part["nets"], 1):
            result[name].append(f"{ref}.{n}")
    return result


def tree(panel, pins):
    remaining = set(pins)
    live = {min(remaining)}
    remaining -= live
    while remaining:
        _, a, b = min(
            (math.dist(panel.pads[a][1], panel.pads[b][1]), a, b) for a in live for b in remaining
        )
        live.add(b)
        remaining.remove(b)
        yield a, b


def pour(board, code, side):
    node = sx.loads(f"""(zone (net {code}) (net_name "GND") (layer "{side}.Cu")
    (uuid "{l.uid("velo-ground-" + side)}") (hatch edge 0.5)
    (connect_pads yes (clearance 0.23)) (min_thickness 0.25)
    (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4))
    (polygon (pts (xy 80.55 60.55)(xy 165.95 60.55)(xy 165.95 110.95)(xy 80.55 110.95))))""")
    board.append(node)


def route(raw, parts, log=None, *, guard=True):
    board = sx.loads(raw.decode())
    panel = Dual(board)
    # Mask and paste apertures have no copper. They are kept on the footprint.
    panel.objects = [item for item in panel.objects if item[1] != -1]
    names = groups(parts)
    jobs = []
    direct = (
        "BST",
        "SW",
        "SWL",
        "RAMP",
        "FB",
        "I_LED",
        "LED_K",
        "RON",
        "ENABLE",
        "PG",
        "CTRL",
        "DIM",
        "TAIL",
        "V3",
        "BRAKE",
        "SENSE",
        "LOW",
        "HIGH",
        "LEVER",
        "GATE",
        "RAW",
        "BAT",
        "VIN",
        "V5",
        "V12",
    )
    need(set(names) == set(direct) | {"GND"}, "nets")
    widths = dict(
        SW=0.46,
        SWL=0.4,
        BST=0.28,
        I_LED=0.36,
        LED_K=0.36,
        RAW=0.45,
        BAT=0.48,
        VIN=0.4,
        V12=0.38,
        V5=0.30,
    )
    for label in direct:
        for a, b in tree(panel, names[label]):
            d = math.dist(panel.pads[a][1], panel.pads[b][1]) * 0.1
            jobs.append(
                (
                    0 if label in ("SWL", "SW", "BST") else 1 if d <= 10 else 2,
                    direct.index(label),
                    d,
                    label,
                    a,
                    b,
                )
            )
    ground = panel.pads[names["GND"][0]][0]
    # Add a return via near each surface ground contact if a straight
    # connection to a through point is not already available.
    stitches = []

    def stitch(pad):
        _, (x, y), through = panel.pads[pad]
        if through:
            return
        width = 0.26
        walls, holes = panel.obstacles(ground, width)
        targets = []
        for i, j, _ in traces.STEPS:
            for delta in range(1, 46):
                a, b = x + i * delta, y + j * delta
                if walls[0, a, b]:
                    break
                if not holes[a, b]:
                    targets.append(((i * i + j * j) * delta**2, a, b))
                    break
        if not targets:
            stitches.append([pad, None])
            return
        _, a, b = min(targets)
        p, q = panel.mm(x, y)
        u, v = panel.mm(a, b)
        seg = sx.loads(
            f'(segment (start {p} {q}) (end {u} {v}) (width {width}) (layer "F.Cu") (net {ground}) (uuid "{l.uid("ground/" + pad)}"))'
        )
        via = sx.loads(
            f'(via (at {u} {v}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net {ground}) (uuid "{l.uid("return/" + pad)}"))'
        )
        panel.segment(seg)
        panel.via(via)
        board.extend([seg, via])
        stitches.append([pad, [u, v]])

    # The lamp driver ground is boxed in by two switches if routed last.
    stitch("U2.2")
    records = []
    for _, _, _, label, a, b in sorted(jobs):
        if log:
            log(label, a, b)
        width = widths.get(label, 0.22)
        start = len(panel.objects)
        try:
            path = panel.join(a, b, width)
        except ValueError:
            if width <= 0.22:
                raise
            width = 0.22
            path = panel.join(a, b, width)
        if guard and label in ("SW", "SWL", "BST"):
            # Virtual obstacle on the reverse side only. No placeholder copper
            # is written. Prevent signal tracks or drills below switching runs.
            for kind, _, layer, m, n, _ in panel.objects[start:]:
                need(kind == "segment" and layer == "F.Cu", "switch route")
                panel.objects.append(("segment", -9, "B.Cu", m, n, 0.58))
        records.append([label, a, b, width, len(path)])
    for pad in names["GND"]:
        if pad != "U2.2":
            stitch(pad)
    for side in ("F", "B"):
        pour(board, ground, side)
    return l.encoded(board), dict(routes=records, stitches=stitches)
