"""Portable report for paired memory trials."""

import json
from pathlib import Path

from .study import save
from .study_stats import analyze


def render(root, data):
    stats = analyze(data)
    save(root / "statistics.json", stats)
    content = dict(
        protocol=data["protocol"],
        trials=data["trials"],
        statistics=stats,
        history={
            k: {c["id"]: c["target_score"] for c in item["history"]["ranked"]}
            for k, item in data["inputs"].items()
        },
    )
    if "split" in data["protocol"]:
        content["views"] = {k: v["observation"] for k, v in data["inputs"].items()}
    payload = json.dumps(content, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = Path(__file__).with_name("study.html").read_text(encoding="utf-8")
    (root / "index.html").write_text(html.replace("__DATA__", payload), encoding="utf-8")
    print(f"Report: {(root / 'index.html').resolve().as_uri()}")
