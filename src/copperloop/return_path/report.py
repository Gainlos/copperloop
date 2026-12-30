"""Self-contained reports based on the same geometry as the verifier."""

import json
from pathlib import Path

from .fixtures import CASES
from .geometry import reference, restore, rings


def diagram(key, case):
    copper = restore(case["plane"])
    valid = reference(copper)
    return dict(
        title=CASES[key].title, reference=rings(valid), islands=rings(copper.difference(valid))
    )


def page(root, template, marker, data):
    html = Path(__file__).with_name(template).read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    path = root / "index.html"
    path.write_text(html.replace(marker, payload), encoding="utf-8")
    print(path.as_uri())


def render(root, data, stats):
    diagrams = {k: diagram(k, c) for k, c in data["cases"].items()}
    page(root, "report.html", "__REPORT_DATA__", dict(**data, stats=stats, diagrams=diagrams))


def render_calibration(root, data, result, *, offline):
    cases = {}
    for key, case in result["cases"].items():
        trials = {
            arm: dict(**trial, bends=len(trial["points"]) - 2)
            for arm, trial in case["trials"].items()
        }
        cases[key] = dict(**diagram(key, case), trials=trials)
    page(
        root,
        "calibration.html",
        "__CALIBRATION__",
        dict(kicad=result["kicad"], model=data["model"], cases=cases, offline=offline),
    )
