"""Render stand-alone evidence using the SVG plots emitted by KiCad."""

import base64
import json
from html import escape
from pathlib import Path
from string import Template

LABELS = {
    "one_target_zone": "One zone on the requested layer and net",
    "boundary_and_clearance": "Outline and clearance match the request",
    "filled_at_least_80_percent": "Refilled copper covers at least 80%",
    "drc_clean": "No DRC errors or unconnected items",
}


def image(path):
    # Keep plotted geometry intact. Use an image context, never inline arbitrary SVG.
    svg = path.read_text(encoding="utf-8")
    for color in ("#C83434", "#4D7FC4"):
        svg = svg.replace(color, "#11685D")
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def badge(passed):
    return '<span class="ok">Pass</span>' if passed else '<span class="fail">Fail</span>'


def render(run: Path, summary: dict):
    before, after = summary["before"], summary["after"]
    goal = summary["goal"]
    rows = "".join(
        f'<tr><th scope="row">{label}</th><td>{badge(before["checks"][key])}</td>'
        f"<td>{badge(after['checks'][key])}</td></tr>"
        for key, label in LABELS.items()
    )
    trace = json.loads((run / "trace.json").read_text(encoding="utf-8"))
    calls = [entry for entry in trace if "args" in entry]
    demo = summary["planner"] == "scripted"
    template = Template(Path(__file__).with_name("review.html").read_text(encoding="utf-8"))
    page = template.substitute(
        kicad=escape(summary["kicad"]),
        planner="Scripted planner" if demo else escape(summary["planner"]),
        approval="Fixture auto-approval" if demo else "Operator approval",
        status=badge(after["passed"]),
        layer=escape(goal["layer"]),
        inset=goal["inset_mm"],
        clearance=goal["clearance_mm"],
        original=image(run / "before.svg"),
        candidate=image(run / "after.svg"),
        initial=f"{before['coverage_pct']:.2f}",
        final=f"{after['coverage_pct']:.2f}",
        rows=rows,
        errors=after["errors"],
        warnings=after["warnings"],
        unconnected=after["unconnected"],
        count=len(calls),
        trace=escape(json.dumps(trace, indent=2, ensure_ascii=False)),
        steps="".join(f"<li>{escape(c['tool'])}</li>" for c in calls),
    )
    (run / "report.html").write_text(page, encoding="utf-8")
