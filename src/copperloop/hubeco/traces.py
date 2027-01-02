"""A bounded multilayer maze router for an existing, unrotated, zoneless board.

Conservatively envelope pads by rectangles. Keep all retained traces and drill
locations fixed. Round to the nearest grid point *inside* each pad. An
independent fresh KiCad check is required even when the maze reports success.
"""

import heapq

import numpy as np
import sexpdata as sx

if __package__:
    from .layout import children, get, refs, require, uid
else:
    from layout import children, get, refs, require, uid

LAYERS = ("F.Cu", "In5.Cu", "In4.Cu", "B.Cu")
STEPS = [(i, j, 14 if i and j else 10) for i in range(-1, 2) for j in range(-1, 2) if i or j]
SIZE = 0.60
PITCH = 0.10
GAP = 0.227
# Panel-local endpoints. Existing nets use existing plated terminals.
LINKS = (
    ("R27.1", "U11.5", 0.20),
    ("U11.1", "C19.1", 0.38),
    ("U11.2", "C19.2", 0.32),
    ("U11.6", "C20.1", 0.38),
    ("C20.1", "J7.1", 0.42),
    ("C20.2", "J7.2", 0.32),
    ("U11.3", "R28.1", 0.15),
    ("U11.4", "R29.2", 0.15),
    ("R30.1", "C19.1", 0.20),
    ("R30.2", "C20.1", 0.18),
    ("R31.1", "C20.1", 0.18),
    ("R31.2", "C20.2", 0.18),
    ("R32.1", "R30.2", 0.15),
    ("R32.2", "R33.1", 0.15),
    ("R33.2", "C19.2", 0.18),
    ("R28.2", "U11.2", 0.18),
    ("R27.2", "C20.2", 0.18),
    ("C19.2", "C20.2", 0.32),
    ("C19.1", "J4.1", 0.50),
    ("J7.2", "J6.2", 0.50),
    ("R29.1", "R26.1", 0.16),
    ("U12.6", "C21.1", 0.18),
    ("U13.6", "C22.1", 0.18),
    ("U12.5", "R34.1", 0.15),
    ("R34.2", "R35.1", 0.15),
    ("R35.1", "U12.4", 0.15),
    ("U13.5", "R36.1", 0.15),
    ("R36.2", "R37.1", 0.15),
    ("R37.1", "U13.3", 0.15),
    ("U12.2", "C21.2", 0.18),
    ("U12.3", "U13.4", 0.15),
    ("U13.2", "C22.2", 0.18),
    ("R35.2", "U12.2", 0.18),
    ("R37.2", "U13.2", 0.18),
    ("U12.3", "R33.1", 0.15),
    ("C21.2", "R33.2", 0.18),
    ("C22.2", "C21.2", 0.18),
    ("C21.1", "C22.1", 0.18),
    ("C21.1", "R29.1", 0.18),
    ("U5.44", "U12.1", 0.14),
    ("U5.45", "U13.1", 0.14),
    ("U5.43", "R28.1", 0.14),
    ("U5.26", "R29.2", 0.14),
)


def coords(node, key):
    return tuple(get(node, key)[1:3])


class Panel:
    def __init__(self, board):
        self.board = board
        box = get(board, "gr_rect")
        self.ox, self.oy = coords(box, "start")
        mx, my = coords(box, "end")
        self.width = round((mx - self.ox) / PITCH) + 1
        self.height = round((my - self.oy) / PITCH) + 1
        require(
            self.width * self.height < 1000000
            and not children(board, "zone")
            and not children(board, "arc"),
            "panel",
        )
        self.pads = {}
        self.objects = []
        for ref, f in refs(board, "footprint").items():
            x, y = coords(f, "at")
            require(get(f, "at")[3:] in ([], [0]) and get(f, "layer")[1] == "F.Cu", "unrotated")
            for pad in children(f, "pad"):
                a, b = coords(pad, "at")
                mid = (x + a, y + b)
                size = coords(pad, "size")
                net = get(pad, "net")[1] if children(pad, "net") else -1
                through = str(pad[2]) != "smd"
                self.pads[ref + "." + pad[1]] = net, self.grid(mid), through
                self.objects.append(("pad", net, None if through else "F.Cu", mid, size, 0.0))
        for item in children(board, "segment"):
            self.segment(item)
        for item in children(board, "via"):
            self.via(item)

    def grid(self, point):
        return round((point[0] - self.ox) / PITCH), round((point[1] - self.oy) / PITCH)

    def mm(self, x, y):
        return round(self.ox + x * PITCH, 4), round(self.oy + y * PITCH, 4)

    def segment(self, item):
        self.objects.append(
            (
                "segment",
                get(item, "net")[1],
                get(item, "layer")[1],
                coords(item, "start"),
                coords(item, "end"),
                get(item, "width")[1] / 2,
            )
        )

    def via(self, item):
        mid = coords(item, "at")
        self.objects.append(("via", get(item, "net")[1], None, mid, mid, get(item, "size")[1] / 2))

    def obstacles(self, net, width):
        walls = np.zeros((len(LAYERS), self.width, self.height), dtype=bool)
        holes = np.zeros((self.width, self.height), dtype=bool)
        for target in (*walls, holes):
            target[:10, :] = target[-10:, :] = target[:, :10] = target[:, -10:] = True
        for kind, code, layer, (x, y), (a, b), r in self.objects:
            if kind == "segment" and net == code:
                continue
            pad = kind == "pad"
            left, right = (x - a / 2, x + a / 2) if pad else (min(x, a), max(x, a))
            low, high = (y - b / 2, y + b / 2) if pad else (min(y, b), max(y, b))
            margin = r + GAP + SIZE / 2 + PITCH
            x1, y1 = self.grid((left - margin, low - margin))
            x2, y2 = self.grid((right + margin, high + margin))
            region = (
                slice(max(0, x1), min(self.width, x2 + 1)),
                slice(max(0, y1), min(self.height, y2 + 1)),
            )
            xx, yy = np.ogrid[region]
            dx = xx * PITCH + self.ox - x
            dy = yy * PITCH + self.oy - y
            if pad:
                dist = np.maximum(abs(dx) - a / 2, 0) ** 2 + np.maximum(abs(dy) - b / 2, 0) ** 2
            elif (x, y) == (a, b):
                dist = dx * dx + dy * dy
            else:
                u, w = a - x, b - y
                t = np.clip((dx * u + dy * w) / (u * u + w * w), 0, 1)
                dist = (dx - t * u) ** 2 + (dy - t * w) ** 2
            holes[region] |= dist < (r + GAP + SIZE / 2) ** 2
            if net != code and (layer is None or layer in LAYERS):
                index = slice(None) if layer is None else LAYERS.index(layer)
                walls[(index, *region)] |= dist < (r + GAP + width / 2) ** 2
        return walls, holes

    def path(self, source, target, width):
        code, origin, start_through = self.pads[source]
        end, (tx, ty), end_through = self.pads[target]
        require(code > 0 and code == end, "net endpoints")
        walls, holes = self.obstacles(code, width)
        queue = []
        best = {}
        prev = {}

        def insert(point, from_point, cost, direction):
            x, y, z = point
            if cost >= best.get(point, 10**10) or walls[z, x, y]:
                return
            best[point] = cost
            prev[point] = from_point
            dx, dy = abs(tx - x), abs(ty - y)
            estimate = 10 * max(dx, dy) + 4 * min(dx, dy) + (400 if z and not end_through else 0)
            heapq.heappush(queue, (cost * 5 + estimate * 6, cost, point, direction))

        for z in range(len(LAYERS) if start_through else 1):
            insert((*origin, z), None, 0, (0, 0))
        while queue and len(best) < 230000:
            _, cost, current, direction = heapq.heappop(queue)
            if best[current] != cost:
                continue
            x, y, z = current
            if (x, y) == (tx, ty) and (z == 0 or end_through):
                points = []
                while current is not None:
                    points.append(current)
                    current = prev[current]
                return compress(points[::-1])
            for i, j, step in STEPS:
                penalty = 0 if direction in ((i, j), (0, 0)) else 18
                insert((x + i, y + j, z), current, cost + step + penalty, (i, j))
            if not holes[x, y]:
                for alt in range(len(LAYERS)):
                    if alt != z:
                        insert((x, y, alt), current, cost + 400, (0, 0))
        raise ValueError(f"no route {source} to {target}: {len(best)} cells")

    def join(self, source, target, width):
        code = self.pads[source][0]
        path = self.path(source, target, width)
        for i, ((x, y, z), (u, w, k)) in enumerate(zip(path[:-1], path[1:], strict=True)):
            a, b = self.mm(x, y)
            c, d = self.mm(u, w)
            token = uid(f"{source}/{target}/{i}")
            if z != k:
                require((a, b) == (c, d), "layer change")
                item = sx.loads(
                    f'(via (at {a} {b}) (size {SIZE}) (drill 0.3) (layers "F.Cu" "B.Cu") (net {code}) (uuid "{token}"))'
                )
                self.via(item)
            else:
                item = sx.loads(
                    f'(segment (start {a} {b}) (end {c} {d}) (width {width}) (layer "{LAYERS[z]}") (net {code}) (uuid "{token}"))'
                )
                self.segment(item)
            self.board.append(item)
        return path


def compress(points):
    result = []
    old = None
    for current, following in zip(points[:-1], points[1:], strict=True):
        direction = tuple(y - x for x, y in zip(current, following, strict=True))
        if direction != old:
            result.append(current)
        old = direction
    return result + [points[-1]]


def route(board, identifiers):
    panel = Panel(board)
    # Escape the controller before local ground stitching closes its corridors.
    for source, target, width in LINKS[-4:] + LINKS[:-4]:
        panel.join(source, target, width)
