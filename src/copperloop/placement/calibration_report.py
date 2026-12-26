"""Self-contained calibration report. Public task files are exported separately."""

import json
from pathlib import Path


def render(root, data, models=None):
    path = root / "index.html"
    html = Path(__file__).with_name("calibration.html").read_text(encoding="utf-8")
    payload = json.dumps(
        dict(**data, models=models or {}), ensure_ascii=False, separators=(",", ":")
    )
    path.write_text(html.replace("__DATA__", payload.replace("<", "\\u003c")), encoding="utf-8")
    print(data["statistics"])
    print(f"Report: {path.resolve().as_uri()}")
