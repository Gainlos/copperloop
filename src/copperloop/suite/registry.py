"""Immutable functional task inventory and explicit relationships between work orders."""

import json
from collections import Counter
from pathlib import Path

from .. import harbor
from ..sense.brief import PROJECT

PROTOCOL = "copperloop-functional-dev-1"
LOCK = Path(__file__).with_name("transport.json")
FAMILIES = {"F01": "adc", "F02": "glitch", "F03": "edges", "F04": "sag"}
TITLES = {
    "circuit": "Select passive values",
    "assembly": "Deliver a linked schematic, board and BOM",
    "sense": "Retune the sense input",
    "receivers": "Retune receiver networks",
    "design": "Design a passive two-port",
    "firmware": "Design a front end and a controller",
    "indicator": "Add a power indicator",
}


def lineage(track, key):
    if track == "firmware":
        return "glitch", None, "design-d02", "controller"
    if track in ("circuit", "assembly"):
        parent = None if track == "circuit" else "circuit-" + key.lower()
        return FAMILIES[key], None, parent, "delivery" if parent else "selection"
    if track == "design":
        if key == "D05":
            return "sag", None, "design-d04", "stricter_window"
        source = "F" + key[1:]
        return FAMILIES[source], None, "circuit-" + source.lower(), "open_layout"
    if track == "sense":
        return "stickhub", PROJECT, "sense-n01" if key == "N02" else None, "receiver"
    if track == "receivers":
        task = harbor.BOARDS[key]
        parent = "sense-n01" if key == "N01" else None
        return task.family, task.source["digest"], parent, "repeat_brief" if parent else "receiver"
    if track == "indicator":
        task = harbor.indicator.ORDERS[key]
        return task.project.family, task.project.source["digest"], None, "addition"
    raise ValueError("Unregistered lineage")


def index():
    result = {}
    for track, tasks in sorted(harbor.TRACKS.items()):
        for key, task in sorted(tasks.items()):
            name = track + "-" + key.lower()
            family, source, parent, role = lineage(track, key)
            result[name] = dict(
                name=name,
                track=track,
                case=key,
                scope="development",
                role=role,
                family=family,
                parent=parent,
                source_sha256=source,
                submission=harbor.INPUTS[track],
                title=TITLES[track],
                brief=(
                    f"{task.rail} at {task.volts} V"
                    if track == "indicator"
                    else task.circuit.brief
                    if track == "receivers"
                    else task.brief
                ),
            )
    return result


def coverage(tasks):
    rows = list(tasks.values())
    return dict(
        variants=len(rows),
        by_track=dict(Counter(r["track"] for r in rows)),
        by_family=dict(Counter(r["family"] for r in rows)),
        source_projects=len({r["source_sha256"] for r in rows if r["source_sha256"]}),
        project_variants=sum(r["source_sha256"] is not None for r in rows),
        synthetic_brief_families=len({r["family"] for r in rows if not r["source_sha256"]}),
        holdout_projects=0,
    )


def registry():
    tasks = index()
    lock = json.loads(LOCK.read_bytes())
    if lock["protocol"] != PROTOCOL or tasks.keys() != lock["tasks"].keys():
        raise ValueError("Functional set differs from transport lock")
    for name, row in tasks.items():
        if row["parent"] and tasks[row["parent"]]["family"] != row["family"]:
            raise ValueError("Inconsistent grouping")
        row.update(lock["tasks"][name])
    return tasks


def selected(track):
    entries = {name: row for name, row in registry().items() if not track or row["track"] == track}
    if not entries:
        raise ValueError("Empty track")
    return entries
