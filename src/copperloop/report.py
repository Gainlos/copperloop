"""Stand-alone, script-free review of each KiCad artifact and the planner's tool use."""

import base64
import json
import re
from html import escape
from pathlib import Path
from string import Template

from .real.grading import LABELS as EDIT_LABELS

LABELS = {
    "one_target_zone": "One GND zone on the selected layer",
    "boundary_and_clearance": "Requested boundary and clearance",
    "routing_preserved": "Tracks, arcs and vias preserved",
    "minimum_coverage": "Copper fill ≥ {target:g}%",
    "drc_clean": "No DRC errors or unconnected items",
}


def image(path, region=None, view=None, anchor=None):
    # Preserve geometry and embed as an image, never as executable inline SVG.
    svg = path.read_text(encoding="utf-8")
    for color in ("#C83434", "#4D7FC4"):
        svg = svg.replace(color, "#11685D")
    if region:
        x, y, u, v = view or region
        w, h = u - x, v - y
        pad = max(w, h) * 0.22
        viewport = f'width="{w + 2 * pad}mm" height="{h + 2 * pad}mm" viewBox="{x - pad} {y - pad} {w + 2 * pad} {h + 2 * pad}"'
        svg = re.sub(r'width="[^"]+mm" height="[^"]+mm" viewBox="[^"]+"', viewport, svg, count=1)
        x, y, u, v = region
        w, h = u - x, v - y
        border = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="#ff922f" stroke-width="0.12" stroke-dasharray="0.35 0.18"/>'
        if anchor:
            border += f'<circle cx="{anchor[0]}" cy="{anchor[1]}" r="0.56" fill="none" stroke="#fcbd32" stroke-width="0.16"/>'
        svg = svg.replace("</svg>", border + "</svg>")
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def badge(passed):
    return '<span class="ok">Pass</span>' if passed else '<span class="fail">Fail</span>'


def card(title, plan, grade, path, target, *, original=False, side=None, view=None):
    side = side or plan["layer"]
    layer = escape(side)
    coverage = grade.get("per_layer_pct", {}).get(side, grade["coverage_pct"])
    state = "base" if original else "pass" if grade["passed"] else "miss"
    note = "No zone" if original else f"{plan['clearance_mm']:g} mm clearance"
    if original and "action" in plan:
        note = "No new zone" if plan["action"] == "local" else "Original plane"
    label = "" if original else badge(grade["passed"])
    return f"""<article class="{state}">
    <div class="label"><h2>{title} <span class="mono">/ {layer}</span></h2>{label}</div>
    <div class="plot"><img src="{image(path, plan.get("region"), view, grade.get("anchor_mm"))}" alt="{title} on {layer} plotted by KiCad"></div>
    <div class="measurement"><div><strong>{coverage:.2f}%</strong><span>{note}</span></div>
    <div class="meter"><i style="width:{coverage}%"></i><b style="left:{target}%"></b></div>
    </div></article>"""


def render(run: Path, summary: dict):
    attempts, after = summary["attempts"], summary["after"]
    target = summary["task"]["min_coverage"]
    first = attempts[0]["plan"]

    view = None
    if "connected_mm2" in after:
        coords = [a["plan"]["region"] for a in attempts]
        view = [
            fn(vals)
            for fn, vals in zip((min, min, max, max), zip(*coords, strict=True), strict=True)
        ]

    def cards_for(side=None):
        suffix = f".{side}.svg" if side else ".svg"
        cards = [
            card(
                "Input",
                first,
                summary["before"],
                run / f"before{suffix}",
                target,
                original=True,
                view=view,
                side=side,
            )
        ]
        for i, item in enumerate(attempts, 1):
            folder = run if i == len(attempts) else run / "attempts" / f"{i:02d}"
            cards.append(
                card(
                    f"Trial {i:02d}",
                    item["plan"],
                    item["grade"],
                    folder / f"after{suffix}",
                    target,
                    side=side,
                    view=view,
                )
            )
        return '<div class="cards">' + "".join(cards) + "</div>"

    cards = cards_for()
    for side in after.get("per_layer_pct", {}):
        if side != first["layer"] and "connected_mm2" not in after:
            cards += f'<details class="layer"><summary>Compare {escape(side)} on the same zone</summary>{cards_for(side)}</details>'

    grades = [summary["before"], *[item["grade"] for item in attempts]]
    headings = "".join(f"<th>Trial {i:02d}</th>" for i in range(1, len(grades)))
    rows = ""
    action = first.get("action")
    labels = EDIT_LABELS if action else LABELS
    for key, label in labels.items():
        if key not in after["checks"]:
            continue
        cells = "".join(f"<td>{badge(grade['checks'][key])}</td>" for grade in grades)
        rows += f'<tr><th scope="row">{label.format(target=target)}</th>{cells}</tr>'
    guard = summary["task"].get("guard")
    if summary["task"].get("protect_net"):
        guard = {"net": summary["task"]["protect_net"], "gap_mm": summary["task"]["gap_mm"]}
    if action:
        if guard:
            values = [
                "—" if g["via_gap_mm"] is None else f"{g['via_gap_mm']:.4f} mm" for g in grades
            ]
            cells = "".join(f"<td>{v}</td>" for v in values)
            rows += f'<tr><th scope="row">{escape(guard["net"])} via gap ≥ {guard["gap_mm"]:g} mm</th>{cells}</tr>'
        if action == "cutout":
            cells = "".join(f"<td>{g['outside_mm2']:.6f}</td>" for g in grades)
            rows += f'<tr><th scope="row">Change beyond edge tolerance (mm²)</th>{cells}</tr>'
        if "connected_mm2" in after:
            for name, get_value in (
                (
                    "Proposed bounds (mm)",
                    lambda i, g: (
                        "—"
                        if not i
                        else ", ".join(f"{v:g}" for v in attempts[i - 1]["plan"]["region"])
                    ),
                ),
                ("Rectangle area (mm²)", lambda i, g: "—" if not i else f"{g['window_mm2']:.2f}"),
                ("Via-connected copper (mm²)", lambda i, g: f"{g['connected_mm2']:.2f}"),
                ("Connected coverage", lambda i, g: f"{g['coverage_pct']:.2f}%"),
            ):
                cells = "".join(f"<td>{get_value(i, g)}</td>" for i, g in enumerate(grades))
                rows += f'<tr><th scope="row">{name}</th>{cells}</tr>'
        for layer in after["per_layer_pct"]:
            if "connected_mm2" in after:
                continue
            cells = "".join(f"<td>{g['per_layer_pct'].get(layer, 0):.2f}%</td>" for g in grades)
            metric = "Window cleared" if action == "cutout" else "Zone fill"
            rows += f'<tr><th scope="row">{metric} · {escape(layer)}</th>{cells}</tr>'
        cells = "".join(f"<td>{g['unconnected']}</td>" for g in grades)
        rows += f'<tr><th scope="row">Unconnected items</th>{cells}</tr>'
    for key, label in (
        ("progress", "Window cleared" if action == "cutout" else "Fill progress"),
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
    title = {"clearance": "Plane clearance", "local": "Local pour", "cutout": "Copper cutout"}.get(
        action, "Ground pour review"
    )
    objective = f"{first['net']} · {target:g}% minimum fill"
    explanation = "Fill is measured inside the target rectangle."
    if not action:
        objective += f" · {first['inset_mm']:g} mm edge inset · Preserve routing"
    elif action == "clearance":
        explanation = (
            "The lowest filled fraction across the targeted plane layers determines coverage."
        )
    else:
        if action == "cutout":
            objective = f"{first['net']} · Remove zone copper on all targeted layers"
            explanation = (
                "An empty window scores 100% clearance only if the original plane covered it."
            )
        objective += " · Window (mm) " + ", ".join(f"{v:g}" for v in first["region"])
        explanation += " The dashed outline marks the requested window."
    if "connected_mm2" in after:
        task = summary["task"]
        title = f"Open pour near {escape(task['reference'])}"
        objective = f"GND via ({after['anchor_mm'][0]:g}, {after['anchor_mm'][1]:g}) mm · ≥ {task['min_area_mm2']:g} mm² connected · ≥ {target:g}% fill"
        explanation = "Dashed rectangles show the proposed bounds at a common scale. Only fill connected to the circled GND via counts."
    if action:
        title = f"{escape(run.name)} · {title}"
    if guard:
        objective += f" · {guard['net']} via gap ≥ {guard['gap_mm']:g} mm"
    page = template.substitute(
        title=title,
        objective=escape(objective),
        explanation=explanation,
        kicad=escape(summary["kicad"]),
        planner=planner,
        approval="Fixture pre-approval" if summary["approval"] == "fixture" else "Manual approval",
        status=badge(after["passed"]),
        cards=cards,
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
