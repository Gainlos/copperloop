"""P1 Galerkin sheet solve, scalar resistivity, equipotential terminals."""

import math

import numpy as np
import shapely as geo
from shapely.geometry import Point

from ..transferlab.contract import need
from . import triangles as tri

RHO = 0.0175
PLATING = 0.020
SNAP = 0.00001


def stamp(xy, cells, twice, labels, thickness):
    """Integral of sigma*t*grad(N_i).grad(N_j) over each triangle."""
    need(thickness > 0, "film")
    a = xy[cells[:, [2, 0, 1]]] - xy[cells[:, [1, 2, 0]]]
    # Rotating each opposite edge by 90 degrees cancels in the dot product.
    k = (a @ a.transpose(0, 2, 1)) * ((thickness / RHO) / (2 * twice))[:, None, None]
    dof = labels[cells]
    r, c = np.broadcast_arrays(dof[:, :, None], dof[:, None, :])
    return r.ravel(), c.ravel(), k.ravel()


def plane(film, terminals, h, shift, t, offset, *, snap=SNAP):
    need(0 < snap <= 0.0001 and film.is_valid, "support")
    cutouts = [geo.set_precision(v, snap) for v in terminals.values()]
    for i, shape in enumerate(cutouts):
        need(shape.area > 0 and all(shape.disjoint(s) for s in cutouts[:i]), "overlap")
        need(shape.difference(film.buffer(3 * snap)).area < 1e-9, "contact_outside")
    exact = film.difference(geo.union_all(list(terminals.values())))
    area = geo.set_precision(film, snap).difference(geo.union_all(cutouts))
    need(
        area.is_valid and abs(area.area - exact.area) < max(0.001, exact.area * 1e-4),
        "quantization",
    )
    need(geo.get_num_geometries(exact) == geo.get_num_geometries(area), "topology")
    vertices, cells, edges, twice, stats = tri.mesh(geo.set_precision(area, 0), h, shift)
    group = tri.contacts(vertices, edges, cutouts, snap * 3)
    ids = np.empty(len(vertices), dtype=np.int32)
    electrode = group >= 0
    ids[electrode] = np.array(list(terminals), dtype=np.int32)[group[electrode]]
    count = int((~electrode).sum())
    ids[~electrode] = np.arange(offset, offset + count)
    return stamp(vertices, cells, twice, ids, t), count, stats


def potentials(size, blocks, ports):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse.linalg import splu

    rows, cols, k = [np.concatenate(items) for items in zip(*blocks, strict=True)]
    G = coo_matrix((k, (rows, cols)), shape=(size, size)).tocsr()
    count, label = connected_components(G, directed=False)
    a, b, *_ = ports.values()
    need(a != b and all(label[j] == label[a] for j in ports.values()), "open_port")
    free = np.flatnonzero(label == label[b])
    free = free[free != b]
    source = np.zeros(size)
    source[a] = 1.0
    source[b] = -1.0
    value = np.zeros(size)
    factor = splu(
        G[free, :][:, free].tocsc(),
        permc_spec="MMD_AT_PLUS_A",
        diag_pivot_thresh=0.0,
        options={"SymmetricMode": True},
    )
    value[free] = factor.solve(source[free])
    currents = G @ value
    need(np.isfinite(value).all() and value[a] > 0, "nonfinite")
    energy = abs(float(value @ currents) - float(value[a]))
    residual = float(abs(currents - source).max())
    return dict(
        nodes=size,
        active=len(free) + 1,
        islands=int(count - 1),
        kcl_na=round(residual * 1e9, 6),
        power_error_nw=round(energy * 1e6, 6),
        mv={p: round(float(value[q]), 10) for p, q in ports.items()},
    )


def assemble(card, net, ports, um, phase, local, *, plating=PLATING):
    need(net in card.metal and 0.001 <= plating <= 0.1, "net")
    m = card.metal[net]
    holes = m.holes
    nh = len(holes)
    size = nh * len(card.planes)
    labels = {h.terminal: i for i, h in enumerate(holes) if h.terminal}
    contact = [Point(h.xy).buffer(h.drill / 2, quad_segs=16) for h in holes]
    paths = []
    info = {}
    z0 = 0.0
    for i, (layer, (z, t)) in enumerate(card.planes.items()):
        if layer not in m.films:
            need(nh == 0, "missing_plane")
            continue
        terms = {nh * i + j: disk for j, disk in enumerate(contact)}
        if i:
            for j, hole in enumerate(holes):
                g = math.pi * hole.drill * plating / (RHO * (z - z0))
                b = i * nh + j
                a = b - nh
                paths.append(([a, a, b, b], [a, b, a, b], [g, -g, -g, g]))
        else:
            for p in ports:
                if p in labels:
                    continue
                need(p in m.pads, "terminal")
                zone = m.pads[p]
                if local and p.startswith("R1."):
                    zone = zone.intersection(zone.centroid.buffer(0.18, quad_segs=32))
                labels[p] = size
                terms[size] = zone
                size += 1
        z0 = z
        h = um / 1000
        if i:
            h *= 4
        element, n, stats = plane(m.films[layer], terms, h, phase, t, size)
        paths.append(element)
        size += n
        info[layer] = stats
    return size, paths, {p: labels[p] for p in ports}, info


def solve(card, net, ports, um, phase, local):
    n, blocks, pins, meta = assemble(card, net, ports, um, phase, local)
    return potentials(n, blocks, pins) | dict(layers=meta)
