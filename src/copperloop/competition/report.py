"""Portable visual comparison. Draw the saved copper, including partially routed boards."""

import json
from pathlib import Path

from shapely import box

from ..board import read_board
from ..planning.geometry import Layout
from .engine import GROUPS, scenes


def render(root, summary):
    views = {}
    for key in summary["controls"]:
        group = GROUPS[key]
        board = read_board(root / f"{key}.kicad_pcb")
        region = box(*group.window)
        pads = {n: scene.pins for n, scene in scenes(board, group).items()}
        obstacles = [
            [[round(x, 5), round(y, 5)] for x, y in g.simplify(0.015).exterior.coords]
            for _, n, g in Layout(board).objects["F.Cu"]
            if n not in group.signals and g.intersects(region)
        ]
        views[key] = dict(
            window=group.window, pins=pads, obstacles=obstacles, keepouts=group.keepouts
        )
    data = json.dumps(dict(**summary, views=views), ensure_ascii=False, separators=(",", ":"))
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    (root / "index.html").write_text(
        template.replace("__COMPETITION_DATA__", data.replace("<", "\\u003c")), encoding="utf-8"
    )
