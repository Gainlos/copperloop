"""Stand-alone, script-free review of each KiCad artifact and the planner's tool use."""

import base64
import json
from html import escape
from pathlib import Path
from string import Template

LABELS = {
    "one_target_zone": "One GND zone on the selected layer",
    "boundary_and_clearance": "Requested boundary and clearance",
    "routing_preserved": "Tracks, arcs and vias preserved",
    "minimum_coverage": "Copper fill ≥ {target:g}%",
    "drc_clean": "No DRC errors or unconnected items",
}


def image(path):
    # Preserve geometry and embed as an image, never as executable inline SVG.
    svg = path.read_text(encoding="utf-8")
    for color in ("#C83434", "#4D7FC4"):
        svg = svg.replace(color, "#11685D")
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def badge(passed):
    return '<span class="ok">Pass</span>' if passed else '<span class="fail">Fail</span>'


def card(title, plan, grade, path, target, *, original=False):
    layer = escape(plan["layer"])
    coverage = grade["coverage_pct"]
    state = "base" if original else "pass" if grade["passed"] else "miss"
    note = "No zone" if original else f"{plan['clearance_mm']:g} mm clearance"
    label = "" if original else badge(grade["passed"])
    return f"""<article class="{state}">
    <div class="label"><h2>{title} <span class="mono">/ {layer}</span></h2>{label}</div>
    <div class="plot"><img src="{image(path)}" alt="{title} on {layer} plotted by KiCad"></div>
    <div class="measurement"><div><strong>{coverage:.2f}%</strong><span>{note}</span></div>
    <div class="meter"><i style="width:{coverage}%"></i><b style="left:{target}%"></b></div>
    </div></article>"""


def render(run: Path, summary: dict):
    attempts, after = summary["attempts"], summary["after"]
    target = summary["task"]["min_coverage"]
    first = attempts[0]["plan"]
    cards = [card("Input", first, summary["before"], run / "before.svg", target, original=True)]
    for i, item in enumerate(attempts, 1):
        path = (
            run / "after.svg" if i == len(attempts) else run / "attempts" / f"{i:02d}" / "after.svg"
        )
        cards.append(card(f"Trial {i:02d}", item["plan"], item["grade"], path, target))

    grades = [summary["before"], *[item["grade"] for item in attempts]]
    headings = "".join(f"<th>Trial {i:02d}</th>" for i in range(1, len(grades)))
    rows = ""
    for key, label in LABELS.items():
        cells = "".join(f"<td>{badge(grade['checks'][key])}</td>" for grade in grades)
        rows += f'<tr><th scope="row">{label.format(target=target)}</th>{cells}</tr>'
    for key, label in (
        ("progress", "Fill progress"),
        ("threshold", "Coverage target"),
        ("preference", f"Preferred layer · {summary['task']['rubric']['preferred_layer']}"),
    ):
        weight = summary["task"]["rubric"][key]
        if weight:
            cells = "".join(f"<td>{grade['points'][key]:g} / {weight}</td>" for grade in grades)
            rows += f'<tr><th scope="row">{label}</th>{cells}</tr>'
    totals = "".join(f"<td><b>{grade['score']:.2f}</b></td>" for grade in grades)
    rows += f'<tr><th scope="row"><b>Score out of 100</b></th>{totals}</tr>'
    trace = json.loads((run / "trace.json").read_text(encoding="utf-8"))
    calls = [entry for entry in trace if "args" in entry]
    usage = summary["usage"]
    demo = summary["planner"] == "scripted"
    tokens = (
        ""
        if demo
        else (f"<span>{usage['input_tokens']:,} in / {usage['output_tokens']:,} out tokens</span>")
    )
    planner = "Scripted planner" if demo else escape(summary["planner"])
    template = Template(Path(__file__).with_name("review.html").read_text(encoding="utf-8"))
    page = template.substitute(
        kicad=escape(summary["kicad"]),
        planner=planner,
        approval="Fixture pre-approval" if summary["approval"] == "fixture" else "Manual approval",
        status=badge(after["passed"]),
        target=f"{target:g}",
        inset=f"{first['inset_mm']:g}",
        cards="".join(cards),
        headings=headings,
        rows=rows,
        errors=after["errors"],
        warnings=after["warnings"],
        unconnected=after["unconnected"],
        turns=usage["requests"],
        seconds=f"{usage['elapsed_seconds']:.2f}",
        tokens=tokens,
        count=len(calls),
        trace=escape(json.dumps(trace, indent=2, ensure_ascii=False)),
        steps="".join(f"<li>{escape(c['tool'])}</li>" for c in calls),
    )
    (run / "report.html").write_text(page, encoding="utf-8")
