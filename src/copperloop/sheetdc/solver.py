"""Finite-volume square copper cells and discrete plated barrels, in milliohms."""

import math

import numpy as np
import shapely as ge

from ..transferlab.contract import need

RHO = 0.0175  # mΩ mm. Room-temperature modelling assumption.
PLATE = 0.020


def network(size, left, right, siemens, terminals, source, sink, *, potentials=False):
    """Solve a passive graph with a 1 A injection. Potentials in mV relative to sink."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse.linalg import spsolve

    a = terminals[source]
    b = terminals[sink]
    need(a != b and 0 <= min(a, b) <= max(a, b) < size, "source_sink")
    need(np.all(np.isfinite(siemens)) and np.min(siemens) > 0, "conductance")
    edges = coo_matrix((siemens, (left, right)), shape=(size, size)).tocsr()
    edges = edges + edges.T
    groups, tags = connected_components(edges, directed=False)
    need(tags[a] == tags[b] and all(tags[k] == tags[b] for k in terminals.values()), "open_port")
    active = tags == tags[b]
    active[b] = False
    keep = np.flatnonzero(active)
    L = -edges
    L.setdiag(L.diagonal() + np.asarray(edges.sum(axis=1)).ravel())
    drive = np.zeros(size)
    drive[a] = 1
    drive[b] = -1
    v = np.zeros(size)
    v[keep] = spsolve(L[keep, :][:, keep].tocsc(), drive[keep], permc_spec="MMD_AT_PLUS_A")
    residual = float(abs(L @ v - drive).max())
    energy = float(np.dot(v, L @ v))
    need(np.isfinite(v).all() and v[a] > 0, "singular")
    bound = max(abs(v[a]), 1) * 1e-7
    need(float(v.min()) >= -bound and float(v.max()) <= float(v[a]) + bound, "maximum_principle")
    meta = dict(
        nodes=size,
        active=len(keep) + 1,
        islands=int(groups - 1),
        kcl_na=round(residual * 1e9, 6),
        power_error_nw=round(abs(energy - v[a]) * 1e6, 6),
        mv={key: round(float(v[i]), 10) for key, i in terminals.items()},
    )
    if potentials:
        return meta, v
    return meta


def _annulus(xs, ys, hole, step):
    x, y = hole.xy
    a = hole.drill / 2
    b = a + min(0.9 * step, 0.4 * (hole.diameter - hole.drill))
    rows = np.flatnonzero(abs(ys - y) <= b)
    cols = np.flatnonzero(abs(xs - x) <= b)
    yy, xx = np.meshgrid(rows, cols, indexing="ij")
    radius = np.hypot(ys[yy] - y, xs[xx] - x)
    return (yy[radius < a], xx[radius < a]), (
        yy[(radius >= a) & (radius <= b)],
        xx[(radius >= a) & (radius <= b)],
    )


def _pairs(cells, thickness):
    for first, second in ((cells[:-1, :], cells[1:, :]), (cells[:, :-1], cells[:, 1:])):
        valid = (first >= 0) & (second >= 0) & (first != second)
        u = first[valid]
        if len(u):
            yield u, second[valid], np.full(len(u), thickness / RHO)


def mesh(card, net, ports, step, offset, *, localized=(), plating=PLATE):
    """Bind only selected SMD ports. All other SMD pads remain resistive copper."""
    need(0.01 <= step <= 1 and 0 <= offset < 1 and 0.001 <= plating <= 0.1, "mesh")
    need(net in card.metal, "missing_net")
    metal = card.metal[net]
    need(set(ports) <= metal.pads.keys() and set(localized) <= set(ports), "terminal")
    bounds = ge.total_bounds(list(metal.films.values()))
    bounds = np.floor(bounds[:2] / step), np.ceil(bounds[2:] / step)
    need(np.prod(bounds[1] - bounds[0]) * len(metal.films) <= 5_000_000, "domain")
    xs, ys = [(np.arange(a, b) + offset) * step for a, b in zip(*bounds, strict=True)]
    holes = [_annulus(xs, ys, h, step) for h in metal.holes]
    layers = len(card.planes)
    contact = {h.terminal: i for i, h in enumerate(metal.holes) if h.terminal}
    pins = {name: contact[name] for name in ports if name in contact}
    size = layers * len(holes)
    edges = []
    previous = None
    for i, (layer, (z, t)) in enumerate(card.planes.items()):
        if layer not in metal.films:
            need(not holes, "layer_skip")
            continue
        sheet = metal.films[layer]
        ge.prepare(sheet)
        mask = ge.intersects_xy(sheet, xs[None, :], ys[:, None])
        # -1 denotes empty space. -2 marks a resistive cell before numbering.
        cells = np.where(mask, np.int32(-2), np.int32(-1))
        for j, (gap, rim) in enumerate(holes):
            barrel = i * len(holes) + j
            cells[gap] = -1
            need(len(rim[0]) >= 3 and np.all(cells[rim] == -2), "barrel")
            cells[rim] = barrel
            if i:
                drill = metal.holes[j].drill
                g = math.pi * drill * plating / ((z - previous) * RHO)
                edges.append(([barrel - len(holes)], [barrel], [g]))
        previous = z
        if layer == "F.Cu":
            for port in ports:
                if port in contact:
                    continue
                pad = metal.pads[port]
                if port in localized:
                    pad = pad.intersection(pad.centroid.buffer(0.18, quad_segs=32))
                where = ge.intersects_xy(pad, xs[None, :], ys[:, None])
                need(where.any() and np.all(cells[where] == -2), "pad")
                cells[where] = size
                pins[port] = size
                size += 1
        rest = cells == -2
        count = int(rest.sum())
        cells[rest] = np.arange(size, size + count, dtype=np.int32)
        size += count
        edges.extend(_pairs(cells, t))
    need(edges and pins.keys() == set(ports), "unmeshed")
    left, right, g = [np.concatenate(chunks) for chunks in zip(*edges, strict=True)]
    return size, left.astype(np.int32), right.astype(np.int32), g, pins


def solve(card, net, ports, um, phase, local):
    localized = [p for p in ports if p.startswith("R1.")] if local else []
    geometry = mesh(card, net, ports, um / 1000, phase, localized=localized)
    return network(*geometry, ports[0], ports[1])
