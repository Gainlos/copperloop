"""Boundary recovery and coverage checks on a single perforated sheet, in mm."""

import numpy as np
import shapely as geo

from ..transferlab.contract import need


def codes(edges, count):
    lo = np.minimum(edges[:, 0], edges[:, 1]).astype(np.int64)
    hi = np.maximum(edges[:, 0], edges[:, 1])
    return lo * count + hi


def constraints(domain, h):
    # GEOS emits separate rings for holes. Keep both ends of every edge.
    rings = geo.get_parts(geo.boundary(geo.segmentize(geo.orient_polygons(domain), h)))
    xy, part = geo.get_coordinates(rings, return_index=True)
    which = np.flatnonzero(part[:-1] == part[1:])
    points, mapping = np.unique(np.round(xy, 10), axis=0, return_inverse=True)
    edges = np.stack((mapping[which], mapping[which + 1]), axis=1)
    need(len(edges) > 2 and np.all(edges[:, 0] != edges[:, 1]), "degenerate_edge")
    need(np.all(np.bincount(edges.flatten()) == 2), "pinched_ring")
    return points, edges


def seeds(domain, h, shift):
    box = np.array(domain.bounds).reshape(2, 2)
    start = np.floor(box[0] / h)
    end = np.ceil(box[1] / h)
    need(np.prod(end - start) <= 1_500_000, "mesh_budget")
    x, y = [(np.arange(lo, hi) + shift) * h for lo, hi in zip(start, end, strict=True)]
    inner = domain.buffer(-h * 0.20, quad_segs=4)
    geo.prepare(inner)
    i, j = np.nonzero(geo.contains_xy(inner, x[None, :], y[:, None]))
    return np.column_stack((x[j], y[i]))


def sides(cells):
    return cells[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)


def _recover(vertices, edges):
    from scipy.spatial import Delaunay

    before = len(edges)
    for _ in range(16):
        need(len(vertices) < 600_000, "point_budget")
        tri = Delaunay(vertices)
        cells = tri.simplices
        count = len(vertices)
        missing = ~np.isin(codes(edges, count), codes(sides(cells), count))
        if not missing.any():
            return vertices, cells, edges, len(edges) - before
        # Split missing constraints, never move or discard original corners.
        a, b = edges[missing].T
        middle = (vertices[a] + vertices[b]) / 2
        idx = np.arange(count, count + len(middle))
        vertices = np.concatenate((vertices, middle))
        edges = np.vstack((edges[~missing], np.column_stack((a, idx)), np.column_stack((idx, b))))
    raise ValueError("unrecovered_boundary")


def inside(cells, edges, count):
    """Flood across unconstrained sides. Oriented rings put copper on the left."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    oriented = sides(cells)
    key = codes(oriented, count)
    borders = codes(edges, count)
    blocked = np.isin(key, borders)
    selected = np.flatnonzero(~blocked)
    order = selected[np.argsort(key[selected])]
    twins = np.flatnonzero(key[order[1:]] == key[order[:-1]])
    a = order[twins] // 3
    b = order[twins + 1] // 3
    adjacency = coo_matrix(
        (np.ones(len(a), dtype=np.int8), (a, b)), shape=(len(cells), len(cells))
    ).tocsr()
    n, labels = connected_components(adjacency, directed=False)
    hit = np.flatnonzero(blocked)

    def directed(rows):
        return rows[:, 0].astype(np.int64) * count + rows[:, 1]

    left = np.isin(directed(oriented[hit]), directed(edges))
    interior = np.unique(labels[hit[left] // 3])
    exterior = np.unique(labels[hit[~left] // 3])
    need(len(interior) + len(exterior) == n and not np.intersect1d(interior, exterior).size, "ring")
    return cells[np.isin(labels, interior)]


def mesh(domain, h, phase):
    need(0.01 <= h <= 2 and 0 <= phase < 1 and domain.is_valid and domain.area > 0, "plane")
    boundary, edges = constraints(domain, h)
    points = np.vstack((boundary, seeds(domain, h, phase)))
    vertices, cells, edges, splits = _recover(points, edges)
    cells = inside(cells, edges, len(vertices))
    count = len(vertices)
    keys, num = np.unique(codes(sides(cells), count), return_counts=True)
    need(
        np.all(num <= 2) and np.array_equal(keys[num == 1], np.sort(codes(edges, count))),
        "boundary",
    )
    need(len(np.unique(cells)) == count, "orphan")
    delta = vertices[cells[:, 1:]] - vertices[cells[:, 0, None]]
    twice = delta[:, 0, 0] * delta[:, 1, 1] - delta[:, 0, 1] * delta[:, 1, 0]
    need(np.all(twice > 1e-15), "degenerate")
    err = abs(float(np.sum(twice)) / 2 - domain.area)
    need(err <= max(1e-8, domain.area * 1e-9), "coverage")
    return (
        vertices,
        cells,
        edges,
        twice,
        dict(
            splits=splits,
            area=round(domain.area, 8),
            error=round(err, 12),
            cells=len(cells),
            min_double_area=float(np.min(twice)),
        ),
    )


def contacts(vertices, edges, electrodes, tolerance):
    """Only an entire shared boundary segment can couple a sheet to a port."""
    pts = geo.points(vertices)
    mids = geo.points(vertices[edges].mean(axis=1))
    markers = np.full(len(vertices), -1, dtype=np.int32)
    for i, e in enumerate(electrodes):
        b = e.boundary
        geo.prepare(b)
        near = geo.dwithin(b, pts, tolerance)
        subset = near[edges].all(axis=1)
        idx = np.flatnonzero(subset)
        idx = idx[geo.dwithin(b, mids[idx], tolerance)]
        hit = np.unique(edges[idx])
        need(len(hit) > 1, "unbound_contact")
        need(np.all(markers[hit] < 0), "shared_port")
        markers[hit] = i
    return markers
