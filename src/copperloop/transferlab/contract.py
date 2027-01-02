"""Data-only definition of a back-side two-resistor monitor cell."""

from math import dist
from uuid import NAMESPACE_URL, uuid5

GRID = (100, 120, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200, 1500, 1800, 2200)
JOBS = {
    "CTL01-cc": ("Net-(J1-CC1)", "Net-(J1-CC2)"),
    "PWR10-cc": ("/CC1", "/CC2"),
    "CTL01-pull": ("Net-(U3-GPIO9)",),
    "PWR05-pull": ("/SCL",),
}
BOUNDS = {
    "CTL01": (59, 79, 91, 109),
    "PWR10": (100, 80, 160, 120),
    "PWR05": (101.85, 100, 138.25, 123.6),
}


def need(ok, code):
    if not ok:
        raise ValueError(code)


def uid(*tokens):
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://github.com/Gainlos/copperloop/transferlab/" + "/".join(map(str, tokens)),
        )
    )


def parts(sources, channels):
    result = []
    for i, (source, c) in enumerate(zip(sources, channels, strict=True)):
        node = f"/PROBE{i}"
        for number, value, net in (
            (701 + 2 * i, c["series_k"], source),
            (702 + 2 * i, c["shunt_k"], "GND"),
        ):
            result.append(
                dict(
                    ref=f"R{number}",
                    value=f"{value}k",
                    nets=[net, node],
                    footprint="CopperLoop:R0603",
                )
            )
        result.append(
            dict(ref=f"TP{701 + i}", value=f"MON{i + 1}", nets=[node], footprint="CopperLoop:TP15")
        )
    return result


def validate(job, channels):
    need(isinstance(job, str) and job in JOBS, "unknown_project_task")
    lowx, lowy, highx, highy = BOUNDS[job.split("-")[0]]

    def point(v):
        need(
            type(v) is list
            and len(v) == 2
            and all(type(x) in (int, float) and 0 < x < 200 and round(x, 6) == x for x in v)
            and lowx <= v[0] <= highx
            and lowy <= v[1] <= highy,
            "coordinate",
        )

    need(type(channels) is list and len(channels) == len(JOBS[job]), "channel_count")
    total = 0
    for c in channels:
        need(
            type(c) is dict
            and set(c) == {"origin", "sign", "tap", "via", "stub", "bends", "series_k", "shunt_k"},
            "channel_shape",
        )
        need(
            all(type(c[k]) is int and c[k] in GRID for k in ("series_k", "shunt_k")),
            "component_grid",
        )
        origin = c["origin"]
        need(
            type(origin) is list
            and len(origin) == 3
            and type(origin[2]) is int
            and origin[2] in (0, 90, 180, 270)
            and type(c["sign"]) is int
            and c["sign"] in (-1, 1),
            "orientation",
        )
        point(origin[:2])
        point(c["tap"])
        need(type(c["via"]) is bool and (c["via"] or c["stub"] is None), "via")
        need(type(c["bends"]) is list and len(c["bends"]) <= 6, "bends")
        chain = [c["tap"], *c["bends"], origin[:2]]
        if c["stub"] is not None:
            chain.insert(0, c["stub"])
        for p in chain:
            point(p)
        for a, b in zip(chain[:-1], chain[1:], strict=True):
            need(a != b, "empty_segment")
            total += dist(a, b)
    need(total <= 40 * len(channels), "lead_budget")
    return dict(
        channels=len(channels), vias=sum(c["via"] for c in channels), lead_mm=round(total, 6)
    )
