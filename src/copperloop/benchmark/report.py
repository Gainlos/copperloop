"""Offline overview. Link each case to its actual PCB plots, checks and trace."""

from html import escape
from pathlib import Path
from string import Template

LABELS = {
    "passed": "Pass",
    "failed": "Miss",
    "error": "Error",
    "exhausted": "Exhausted",
    "unexpected_pass": "Unexpected pass",
    "inconclusive": "Inconclusive",
}


def row_html(row):
    status = row["status"]
    name = escape(row["id"])
    link = name if row["error"] else f'<a href="{name}/report.html">{name} ↗</a>'
    attempts = row["attempts"]

    def step(item):
        reasons = {
            "connected_area": "area",
            "via_gap": "via gap",
            "drc_clean": "DRC",
            "locality": "scope",
        }
        note = " + ".join(reasons[k] for k in item.get("failed_checks", []) if k in reasons)
        warning = f" <em>{note}</em>" if note else ""
        area = f" · {item['connected_mm2']:.2f} mm²" if "connected_mm2" in item else ""
        return f'<span class="step">{escape(item["layer"])} · {item["clearance_mm"]:g} mm{area} <b>{item["coverage_pct"]:.2f}%</b>{warning}</span>'

    steps = " <span class='arrow'>→</span> ".join(step(a) for a in attempts)
    if row["error"]:
        steps = escape(row["error"])
    score = "—" if row["category"] == "control" else f"{row['score']:.2f}"
    layout = escape(row["layout"])
    if row.get("objective"):
        layout += " · " + escape(row["objective"]["reference"])
    return f"""<tr><th scope="row">{link}</th><td>{layout}</td>
        <td>{row["target_pct"]:g}%</td><td>{len(attempts)}/{row["budget"]}</td><td>{steps}</td>
        <td>{score}</td><td><span class="{status} mark">{LABELS[status]}</span></td></tr>"""


def render(root: Path, summary: dict):
    metrics = summary["metrics"]
    rows = summary["cases"]
    sections = ""
    for category, title in (
        ("open", "Open planning · connected area and fill"),
        ("fixed", "Fixed configuration"),
        ("choice", "Two options"),
        ("search", "Budgeted search"),
        ("clearance", "Existing plane · clearance"),
        ("cutout", "Existing plane · window cleared"),
        ("local", "Local pour · window fill"),
        ("repair", "Local repair · restore connectivity"),
        ("control", "Negative controls"),
    ):
        group = [row for row in rows if row["category"] == category]
        if group:
            sections += f'<tr class="group"><th colspan="7">{title} · {len(group)}</th></tr>'
            sections += "".join(row_html(row) for row in group)
    template = Template(Path(__file__).with_name("overview.html").read_text(encoding="utf-8"))
    usage = metrics["reported_usage"]
    tokens = ""
    if usage["input_tokens"] is not None:
        tokens = f" · {usage['input_tokens']:,} in / {usage['output_tokens']:,} out tokens"

    def ratio(numerator, denominator):
        return f"{numerator} / {denominator}" if denominator else "—"

    page = template.substitute(
        heading="Open pour planning"
        if summary["dataset"] == "open-pour-v1"
        else "Zone editing benchmark"
        if summary["dataset"] == "real-zones-v1"
        else "Ground pour benchmark",
        solved=ratio(metrics["passed"], metrics["tasks"]),
        first=ratio(metrics["first_passed"], metrics["tasks"]),
        recovery=ratio(metrics["recovered"], metrics["recovery_opportunities"]),
        controls_label="Graded edits"
        if summary["dataset"] == "open-pour-v1"
        else "Controls exhausted",
        controls=str(sum(len(r["attempts"]) for r in rows))
        if summary["dataset"] == "open-pour-v1"
        else ratio(metrics["exhausted"], metrics["controls"]),
        caption="Each proposal uses the planner’s own rectangle. Select a case for bounds, connected area and tool calls."
        if summary["dataset"] == "open-pour-v1"
        else "Controls are excluded from completion and score. Select a case to inspect the board and tool trace.",
        errors=metrics["errors"],
        rows=sections,
        dataset=escape(summary["dataset"]),
        strategy=escape(summary["strategy"]),
        planner=escape(summary["planner"]),
        kicad=escape(summary["kicad"]),
        count=len(rows),
        tokens=tokens,
        score="—" if metrics["mean_score"] is None else f"{metrics['mean_score']:.2f}",
        seconds=usage["elapsed_seconds"] or 0,
    )
    (root / "index.html").write_text(page, encoding="utf-8")
