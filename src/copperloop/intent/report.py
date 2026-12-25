"""Self-contained review of the input, the proposed edits and the host's checks."""

import json
from pathlib import Path

from shapely import box

from ..board import read_board
from ..planning.geometry import Layout
from .dataset import TASKS


def render(root, summary):
    views = {}
    for key, item in summary["inputs"].items():
        group = TASKS[key].group
        if group.id in views:
            continue
        board = read_board(root / f"{group.id}.kicad_pcb")
        region = box(*group.window)
        obstacles = [
            [[round(x, 5), round(y, 5)] for x, y in g.simplify(0.015).exterior.coords]
            for _, n, g in Layout(board).objects["F.Cu"]
            if n not in group.signals and g.intersects(region)
        ]
        pins = {n: obj["pins"] for n, obj in item["observation"]["targets"].items()}
        views[group.id] = dict(
            window=group.window, pins=pins, obstacles=obstacles, keepouts=group.keepouts
        )
    data = json.dumps(dict(**summary, views=views), ensure_ascii=False, separators=(",", ":"))
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    (root / "index.html").write_text(
        template.replace("__INTENT_DATA__", data.replace("<", "\\u003c")), encoding="utf-8"
    )
