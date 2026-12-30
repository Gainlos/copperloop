"""Self-contained report based on the same geometry as the verifier."""

import json
from pathlib import Path

from .fixtures import CASES
from .geometry import reference, restore, rings


def render(root, data, stats):
    diagrams = {}
    for k, c in data["cases"].items():
        copper = restore(c["plane"])
        valid = reference(copper)
        diagrams[k] = dict(
            title=CASES[k].title, reference=rings(valid), islands=rings(copper.difference(valid))
        )
    payload = json.dumps(
        dict(**data, stats=stats, diagrams=diagrams), ensure_ascii=False, allow_nan=False
    ).replace("<", "\\u003c")
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    path = root / "index.html"
    path.write_text(template.replace("__REPORT_DATA__", payload), encoding="utf-8")
    print(path.as_uri())
