"""Offline review of the measured copper. The view contains no provider text."""

import json
from pathlib import Path

from ..board import read_board
from .board import CASES, Scene


def render(root, summary):
    scenes = {}
    for level in summary["controls"]:
        scene = Scene(read_board(root / f"{level}.kicad_pcb"), CASES[level])

        def polygon(g):
            return [[round(x, 5), round(y, 5)] for x, y in g.simplify(0.01).exterior.coords]

        scenes[level] = dict(
            **scene.describe(),
            objective=scene.case.objective,
            obstacles=[[polygon(g) for _, g in layer] for layer in scene.obstacles],
            pads=[polygon(g) for g in scene.pads.values()],
        )
    data = json.dumps(
        dict(**summary, scenes=scenes), ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    (root / "index.html").write_text(template.replace("__ROUTING_DATA__", data), encoding="utf-8")
