"""Identities shared by two otherwise independent engineering-file adapters."""

from uuid import NAMESPACE_URL, uuid5


def uid(*labels):
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://github.com/Gainlos/copperloop/SNS07/extension/" + "/".join(map(str, labels)),
        )
    )


def footprint(ref):
    if ref.startswith("R"):
        return "Resistor_SMD:R_0603_1608Metric"
    if ref.startswith("C"):
        return "Capacitor_SMD:C_0805_2012Metric"
    if ref == "TP101":
        return "TestPoint:TestPoint_Pad_D1.5mm"
    raise ValueError("unsupported_part")


SAMPLE_PARTS = [
    dict(ref="R101", value="22k", nets=["/LED_PWM", "/MON"], x=104, y=104, angle=0),
    dict(ref="C101", value="1u", nets=["/MON", "GND"], x=108, y=104, angle=0),
    dict(ref="TP101", value="MON", nets=["/MON"], x=106, y=107, angle=0),
]
SAMPLE_TRACKS = []

INPUT = "/LED_PWM"
MON = "/MON"
GROUND = "GND"
NODES = (INPUT, GROUND, MON, "/T1", "/T2", "/T3", "/T4")
RESISTORS = tuple(
    f"{r}k" for r in (10, 15, 22, 27, 33, 39, 47, 56, 68, 82, 100, 150, 220, 330, 470, 680)
) + ("1M",)
CAPACITORS = tuple(f"{c}n" for c in (1, 10, 22, 47, 68, 82, 100, 120, 150, 180, 220, 330, 470)) + (
    "1u",
)
WIDTHS = (0.2, 0.25, 0.3, 0.4)
MAX_SEGMENTS = 50
MAX_LENGTH = 65.0


def in_bounds(x, y):
    return all(
        type(n) in (int, float) and lo <= n <= hi and round(n, 6) == n
        for n, lo, hi in ((x, 100.4, 149.6), (y, 100.4, 133.6))
    )


def topology(parts):
    import re
    from collections import Counter

    from ..suite.pack import require

    require(type(parts) is list and 2 <= len(parts) <= 6, "extension_size")
    refs = set()
    nodes = Counter()
    for part in parts:
        require(
            type(part) is dict and part.keys() == {"ref", "value", "nets", "angle", "x", "y"},
            "part_fields",
        )
        ref = part["ref"]
        nets = part["nets"]
        require(
            isinstance(ref, str) and re.fullmatch(r"[RC]10[1-5]|TP101", ref) and ref not in refs,
            "part_reference",
        )
        require(isinstance(nets, list) and all(n in NODES for n in nets), "net_id")
        if ref == "TP101":
            require(part["value"] == "MON" and nets == [MON], "test_point")
        else:
            require(part["value"] in (RESISTORS if ref[0] == "R" else CAPACITORS), "part_value")
            require(len(nets) == 2 and nets[0] != nets[1], "part_connections")
        require(
            in_bounds(part["x"], part["y"])
            and type(part["angle"]) is int
            and part["angle"] in (0, 90, 180, 270),
            "placement",
        )
        refs.add(ref)
        nodes.update(nets)
    require("TP101" in refs and nodes[MON] >= 2 and nodes[INPUT] >= 1, "missing_terminal")
    require(
        all(count >= 2 for net, count in nodes.items() if net not in (INPUT, GROUND)),
        "floating_terminal",
    )
    # Reject entirely detached islands without preselecting a circuit.
    reached = {INPUT}
    for _ in parts:
        for part in parts:
            group = set(part["nets"])
            if group & reached:
                reached.update(group)
    require(reached == nodes.keys(), "disjoint_netlist")
    return nodes


def validate(parts, tracks):
    from itertools import pairwise
    from math import dist

    from ..suite.pack import require

    nodes = topology(parts)
    require(type(tracks) is list and len(tracks) <= MAX_SEGMENTS, "tracks")
    seen = set()
    length = 0
    for track in tracks:
        require(
            type(track) is dict and track.keys() == {"net", "layer", "width", "points"},
            "segment_fields",
        )
        require(
            isinstance(track["net"], str)
            and track["net"] in nodes
            and track["layer"] in ("F.Cu", "B.Cu")
            and track["width"] in WIDTHS,
            "wire_properties",
        )
        path = track["points"]
        require(
            type(path) is list
            and 2 <= len(path) <= MAX_SEGMENTS + 1
            and all(type(p) is list and len(p) == 2 and in_bounds(*p) for p in path),
            "coordinates",
        )
        for a, b in pairwise(path):
            key = (track["layer"], *sorted((tuple(a), tuple(b))))
            require(a != b and key not in seen, "degenerate_segment")
            seen.add(key)
            length += dist(a, b)
    require(len(seen) <= MAX_SEGMENTS and length <= MAX_LENGTH, "trace_budget")
    return dict(segments=len(seen), length_mm=round(length, 6), passives=len(parts) - 1)
