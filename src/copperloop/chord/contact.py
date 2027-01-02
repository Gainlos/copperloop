"""Net-blind connectivity and spacing for the orthogonal 1.27 mm fixture grid.

Lengths and radii below are in integer micrometres. Same-layer centre lines have
integer-grid endpoints, so a closest pair can always be chosen on the lattice.
For crossing segments the intersection itself is a lattice vertex. Otherwise an
endpoint, or its orthogonal projection, attains the continuous minimum distance.

A plated barrel joins both sides of its annular land. The shortest possible line
is longer than either drilled diameter: any centre-line crossing the hole also
touches the surrounding ring. Distinct drills are checked separately.
"""

_PITCH = 1270
_WIDTH, _HEIGHT = 76, 60
_LAYERS = ("F.Cu", "B.Cu")
_TRACK, _PAD, _VIA = (150, 0), (900, 450), (400, 200)
_EDGE, _GAP, _DRILL_GAP = 500, 250, 250
# 2 * 900 + 250 < 2 * 1270, so no clearance or contact interacting pair
# can be more than one lattice step apart along either coordinate.
_FORWARD = ((0, 1), (1, -1), (1, 0), (1, 1))


def _row(row, size):
    if type(row) is not list or len(row) != size:
        raise ValueError("row_shape")
    return row


def _point(x, y, radius):
    if type(x) is not int or type(y) is not int:
        raise ValueError("grid_coordinate")
    if min(x, y, _WIDTH - x, _HEIGHT - y) * _PITCH < _EDGE + radius:
        raise ValueError("copper_edge")
    return x, y


def _join(graph, u, v):
    graph.setdefault(u, set()).add(v)
    graph.setdefault(v, set()).add(u)


def _holes(pads, vias):
    holes, terminals = {}, {}
    seen = set()
    for row in pads:
        ref, pin, x, y = _row(row, 4)
        if not all(type(s) is str and s.strip() for s in (ref, pin)):
            raise ValueError("terminal_name")
        if (ref, pin) in seen:
            raise ValueError("duplicate_terminal")
        seen.add((ref, pin))
        pos = _point(x, y, _PAD[0])
        if pos in holes:
            raise ValueError("stacked_drill")
        terminals[pos] = [ref, pin]
        holes[pos] = _PAD
    for row in vias:
        x, y = _row(row, 2)
        pos = _point(x, y, _VIA[0])
        if pos in holes:
            raise ValueError("stacked_drill")
        holes[pos] = _VIA
    return holes, terminals


def _lines(graph, tracks):
    steps = 0
    for row in tracks:
        layer, x, y, u, v = _row(row, 5)
        if type(layer) is not str or layer not in _LAYERS:
            raise ValueError("layer")
        start = _point(x, y, _TRACK[0])
        end = _point(u, v, _TRACK[0])
        if (x == u) == (y == v):
            raise ValueError("line_direction")
        dx = (u > x) - (u < x)
        dy = (v > y) - (v < y)
        steps += abs(u - x) + abs(v - y)
        while start != end:
            nxt = (start[0] + dx, start[1] + dy)
            _join(graph, (layer, start), (layer, nxt))
            start = nxt
    unique = sum(map(len, graph.values())) // 2
    return steps, steps - unique


def _contacts(graph, holes):
    for p in holes:
        _join(graph, (_LAYERS[0], p), (_LAYERS[1], p))
    close = []
    redundant = set()
    for a in graph:
        layer, (x, y) = a
        radius, drill = holes.get(a[1], _TRACK)
        for dx, dy in _FORWARD:
            b = (layer, (x + dx, y + dy))
            if b not in graph:
                continue
            other, bore = holes.get(b[1], _TRACK)
            distance2 = (dx * dx + dy * dy) * _PITCH**2
            if drill and bore and distance2 < (drill + bore + _DRILL_GAP) ** 2:
                raise ValueError("drill_spacing")
            if distance2 <= (radius + other) ** 2:
                _join(graph, a, b)
                if {radius, other} == {_VIA[0], _PAD[0]}:
                    redundant.add(a[1] if radius == _VIA[0] else b[1])
            elif distance2 < (radius + other + _GAP) ** 2:
                # The same connected copper may approach itself at another vertex.
                close.append((a, b))
    return close, sorted(map(list, redundant))


def _components(graph, terminals):
    labels, groups = {}, []
    for node, neighbours in graph.items():
        if len(neighbours) == 1 and node[1] not in terminals:
            raise ValueError("open_end")
        if node in labels:
            continue
        group = []
        pending = [node]
        labels[node] = len(groups)
        while pending:
            current = pending.pop()
            layer, p = current
            if layer == _LAYERS[0] and p in terminals:
                group.append(terminals[p])
            for other in graph[current]:
                if other not in labels:
                    labels[other] = len(groups)
                    pending.append(other)
        if not group:
            raise ValueError("copper_island")
        groups.append(sorted(group))
    return labels, sorted(groups)


def analyze(pads: list, tracks: list, vias: list) -> dict:
    """Return sorted physical pin groups, without inferring intended connections.

    Unwired terminals are singleton groups. Length sums all supplied segments.
    The overlap metric counts duplicate centre-line length on the same side.
    Redundant vias list only barrels directly touching a through-hole land.
    """
    if any(type(rows) is not list for rows in (pads, tracks, vias)):
        raise ValueError("geometry_lists")
    holes, terminals = _holes(pads, vias)
    graph = {}
    length, overlap = _lines(graph, tracks)
    close, redundant = _contacts(graph, holes)
    labels, groups = _components(graph, terminals)
    if any(labels[u] != labels[v] for u, v in close):
        raise ValueError("copper_spacing")
    return dict(
        groups=groups,
        length_um=length * _PITCH,
        via_count=len(vias),
        overlap_um=overlap * _PITCH,
        redundant_vias=redundant,
    )
