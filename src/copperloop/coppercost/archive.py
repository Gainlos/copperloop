"""Bind route estimates to archived project hashes and native readback."""

from collections import defaultdict
from math import fsum

from shapely import LineString, union_all

from ..docking.contract import pin
from ..netboard import recover
from ..netboard import runner as samples
from ..netdelivery import runner as runs
from ..netwindow import nodes
from ..revision import core
from ..transferlab.contract import need
from . import geometry as geo


def independent(a, b):
    """A second calculation with the GEOS line set operations."""

    def union(item):
        parts = defaultdict(list)
        for net, side, width, x, y, u, v in item["tracks"]:
            parts[net, side, width].append(LineString([(x, y), (u, v)]))
        return {k: union_all(v) for k, v in parts.items()}

    old, new = union(a), union(b)
    empty = LineString()
    totals = defaultdict(list)
    for k in sorted(old.keys() | new.keys()):
        x = old.get(k, empty)
        y = new.get(k, empty)
        totals[k[0]].append(((x - y).length, (y - x).length, (x & y).length))
    return {
        k: tuple(fsum(c) / geo.SCALE for c in zip(*rows, strict=True)) for k, rows in totals.items()
    }


def read(path, record):
    files = core._read_snapshot(path, record["files"])
    board = geo.parse(files[recover.BOARD])
    need(
        geo.length(board) == record["mm"]
        and len(board["holes"]) == record["vias"]
        and len(board["tracks"]) == record["segments"],
        "project geometry",
    )
    return board


def matrices(base):
    meta, _ = samples.load(base / "v105")
    _, study, groups = runs.load(base / "v107")
    return meta["deliveries"]["batch"], study, groups


def extract(base, fixtures, campaigns):
    need(len(fixtures) == len(campaigns) == 2, "batches")
    sample, _, groups = matrices(base)
    circuits = {}
    for root in fixtures:
        for k, row in sample.items():
            info = row["check"]
            top = tuple(info["topology"])
            raw = read(root / k / "project", info)
            need(raw == circuits.setdefault(top, raw), "repeat circuit")
    need(set(circuits) == set(nodes.TOPOLOGIES), "coverage")
    for root, group in zip(campaigns, groups, strict=True):
        for k, row in group.items():
            info = row["delivery"]
            if info:
                actual = read(root / k / "project", info)
                need(actual == circuits[tuple(info["topology"])], "transfer")
    return [circuits[t] for t in nodes.TOPOLOGIES]


def audit(archive, base):
    sample, study, groups = matrices(base)
    tables = {}
    for top, item in zip(nodes.TOPOLOGIES, archive, strict=True):
        diff = geo.compare(archive[0], item)
        geos = independent(archive[0], item)
        need(set(geos) == set(diff["nets"]), "network scope")
        for net, vals in diff["nets"].items():
            need(
                all(
                    abs(a - vals[k]) <= 0.000001
                    for a, k in zip(geos[net], ("removed", "added", "kept"), strict=True)
                ),
                "independent",
            )
            if net not in recover.changed_nets(top):
                need(
                    all(not vals[k] for k in ("removed", "added", "via_removed", "via_added")),
                    "unauthorized copper",
                )
        totals = diff["total"]
        tables[top] = dict(
            geometry=pin(item),
            change=diff,
            mm=round(totals["removed"] + totals["added"], 6),
            vias=totals["via_removed"] + totals["via_added"],
        )

    def check(record, reports):
        top = tuple(record["topology"])
        raw = archive[nodes.TOPOLOGIES.index(top)]
        recover.native(reports, recover.pinout(top))
        need(
            geo.length(raw) == record["mm"]
            and len(raw["holes"]) == record["vias"]
            and len(raw["tracks"]) == record["segments"],
            "receipt",
        )
        return pin(record["files"])

    original = {k: check(v["check"], v["reports"]) for k, v in sample.items()}
    delivered = []
    for group in groups:
        for row in group.values():
            info = row["delivery"]
            if info:
                receipt = study["receipts"][pin(info["files"])]
                delivered.append(check(info, receipt["reports"]))
    return dict(
        samples=len(original) * 2,
        decisions=len(delivered),
        unique_deliveries=len(set(delivered)),
        identities=pin([original, delivered]),
        changes=[dict(topology=list(k), **row) for k, row in tables.items()],
    )
