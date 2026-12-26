"""Render actual saved courtyards, pads and routing probes in a portable HTML file."""

import json
from pathlib import Path

from shapely import box

from ..board import children, read_board
from ..planning.geometry import pads
from .board import courtyard, pins, ref
from .memory import paired_outcomes
from .trade import comparisons


def outline(shape):
    return [[round(x, 5), round(y, 5)] for x, y in shape.exterior.coords]


def objects(root, moving, area, selected):
    result = []
    for fp in children(root, "footprint"):
        name = ref(fp)
        if (name in moving) != selected:
            continue
        shape = courtyard(fp)
        if shape.is_empty or (not selected and not shape.intersects(area)):
            continue
        result.append(
            dict(
                name=name,
                body=outline(shape),
                pads=[(p[1], outline(g)) for p, _, g, sides in pads(fp) if "F.Cu" in sides],
            )
        )
    return result


def render(root, data):
    source = read_board(root / "unrouted.kicad_pcb")
    signals = {name: net for name, (_, net) in pins(source).items()}
    scenes = {}
    for key, item in data["inputs"].items():
        obs = item["observation"]
        points = list(obs["fixed_pins"].values())
        x, y, u, v = obs["window"]
        xs, ys = zip(*points, strict=True)
        bounds = (min(x, *xs) - 1, min(y, *ys) - 1, max(u, *xs) + 1, max(v, *ys) + 1)
        area = box(*bounds)
        moving = obs["moving"]
        poses = {}
        for path in sorted((root / key).rglob("placed.kicad_pcb")):
            name = path.parent.relative_to(root / key).as_posix()
            poses[name] = objects(read_board(path), moving, area, True)
        scenes[key] = dict(
            bounds=bounds,
            fixed=objects(source, moving, area, False),
            terminals={name: signals[name] for name in obs["fixed_pins"]},
            poses=poses,
        )
    transfer = paired_outcomes(data)
    if transfer:
        (root / "transfer.json").write_text(json.dumps(transfer, indent=2) + "\n", encoding="utf-8")
    paired = comparisons(data["cases"])
    if paired:
        (root / "tradeoffs.json").write_text(json.dumps(paired, indent=2) + "\n", encoding="utf-8")
    payload = json.dumps(dict(**data, scenes=scenes), ensure_ascii=False, separators=(",", ":"))
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    (root / "index.html").write_text(
        template.replace("__TRADEOFFS__", json.dumps(paired)).replace(
            "__PLACEMENT_DATA__", payload.replace("<", "\\u003c")
        ),
        encoding="utf-8",
    )
