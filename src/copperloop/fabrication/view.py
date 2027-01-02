"""Derive the viewer's geometry directly from the reviewed plot bytes."""

from ..comparison.plan import read
from ..suite.pack import require
from . import audit, export, geometry


def diagram(design, plots):
    layers = {name: geometry.parse(name, raw) for name, raw in plots.items()}
    pins = geometry.demands(design)
    return dict(layers=layers, pins=pins, outcome=geometry.inspect(design, plots))


def contents(folder):
    data = read(folder / "plots.json")
    result = audit.summarize(data)
    require(
        result == read(folder / "summary.json") and result["complete"],
        "Incomplete plot calibration",
    )
    designs = {}
    alterations = {}
    for t, stats in zip(data["trials"], result["trials"], strict=True):
        r = t["record"]
        if r["status"] != "plotted":
            continue
        key = r["task"] + "/" + t["arm"]
        design = export.expected(r["task"], export.decode(r["task"], r["input"].encode()))
        drawings = r["plots"]
        designs[key] = dict(
            **diagram(design, drawings), drc_clean=stats["drc_clean"], saved=stats["saved"]
        )
        if key == "P01/joint":
            for name, changed in audit.mutations(design, drawings).items():
                if result["mutations"][name]["status"] != "unsupported":
                    alterations[name] = diagram(design, changed)
    return dict(
        summary={k: v for k, v in result.items() if k != "trials"},
        designs=designs,
        alterations=alterations,
    )
