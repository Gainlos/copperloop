"""Replay labeled repairs against native KiCad, keeping map and verdict errors separate."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely import LineString, Point

from ..eco.runner import write
from ..return_path.geometry import restore
from ..trial import kicad_version
from . import open_map, spatial
from .audit import require, verify_grade
from .board import Route, submit
from .metrics import OUTCOMES
from .registry import prepare, registry
from .session import compact

CASES = Path(__file__).with_name("grader_cases.json")


def load_cases():
    """Fixed expectations are review inputs. Never learn them from the current scorer."""
    fixtures = json.loads(CASES.read_bytes())
    tasks = registry()
    ids = set()
    seen = set()
    for case in fixtures:
        name = case["id"]
        task = case["task"]
        spec = tasks[task]["spec"]
        route = Route(waypoints=case["waypoints"]).path(spec["ends"])
        key = (task, compact(route))
        require(name and name not in ids and key not in seen, "duplicate fixture")
        require(case["expected"] in OUTCOMES and bool(case["purpose"]), "case label")
        require(case.get("map") in (None, "clear", "intrusion"), "map label")
        require(
            isinstance(case["failed_checks"], list)
            and all(isinstance(k, str) for k in case["failed_checks"]),
            "expected checks",
        )
        ids.add(name)
        seen.add(key)
    for task in tasks:
        labels = {c["expected"] for c in fixtures if c["task"] == task}
        require({"passed", "projection"} <= labels, "missing reference or no-op")
    return fixtures


def compare(case, grade, geometry):
    """Compare acceptance, failure attribution and optional map label independently."""
    expected = case["expected"]
    if grade["passed"] != (expected == "passed"):
        verdict = "false_accept" if grade["passed"] else "false_reject"
    elif grade["outcome"] != expected or any(
        grade.get("checks", {}).get(k) is not False for k in case["failed_checks"]
    ):
        verdict = "wrong_reason"
    else:
        verdict = "match"
    map_error = None
    if "map" in case:
        if geometry is None:
            map_error = "missing_measurement"
        elif geometry["open_intrusion_mm"] > 0 and case["map"] == "clear":
            map_error = "false_block"
        elif geometry["open_intrusion_mm"] == 0 and case["map"] == "intrusion":
            map_error = "missed_intrusion"
    return dict(verdict=verdict, map_error=map_error)


def measure(grade, legacy, view):
    if not grade.get("checks", {}).get("chain"):
        return None
    line = LineString(grade["points"])
    return dict(
        merged_overlap_mm=round(line.intersection(legacy).length, 6),
        open_intrusion_mm=round(open_map.interior_length(line, view["blocked"]), 6),
    )


def summarize(rows):
    return dict(
        cases=len(rows),
        positives=sum(r["expected"] == "passed" for r in rows),
        negatives=sum(r["expected"] != "passed" for r in rows),
        false_accepts=sum(r["verdict"] == "false_accept" for r in rows),
        false_rejects=sum(r["verdict"] == "false_reject" for r in rows),
        wrong_reasons=sum(r["verdict"] == "wrong_reason" for r in rows),
        map_labels=sum(r["map"] is not None for r in rows),
        merged_false_blocks=sum(
            r["map"] == "clear"
            and r["geometry"] is not None
            and r["geometry"]["merged_overlap_mm"] > 0
            for r in rows
        ),
        merged_missed_intrusions=sum(
            r["map"] == "intrusion"
            and r["geometry"] is not None
            and r["geometry"]["merged_overlap_mm"] == 0
            for r in rows
        ),
        open_false_blocks=sum(r["map_error"] == "false_block" for r in rows),
        open_missed_intrusions=sum(r["map_error"] == "missed_intrusion" for r in rows),
        map_errors=sum(r["map_error"] is not None for r in rows),
    )


def audit(cache):
    cases = load_cases()
    rows = []
    cards = {}
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for task, rec in registry().items():
            board = prepare(task, folder / task, cache)
            require(board.spec == rec["spec"], "task drift")
            view = open_map.public(board)
            old = spatial.public(board)
            require(
                view["reference"] == old["reference"]
                and view["brief"] == dict(old["brief"], blocked_rule=open_map.RULE),
                "unrelated geometry changed",
            )
            merged = restore(old["blocked"])
            regions = open_map.BlockedMap(view["blocked"])
            ends = [Point(p) for p in board.spec["ends"]]
            require(not any(regions.contains(p) for p in ends), "terminal inside a mapped obstacle")
            cards[task] = dict(
                project=board.spec["project"],
                split="development",
                merged_ends_inside=[merged.contains(p) for p in ends],
                open_ends_inside=[regions.contains(p) for p in ends],
                blocked_polygons=len(view["blocked"]),
            )
            for i, case in enumerate(cases, 1):
                if case["task"] != task:
                    continue
                grade = submit(board, case["waypoints"], folder / f"case-{i}")
                verify_grade(grade, board.spec)
                if grade.get("checks", {}).get("chain"):
                    require(
                        grade["points"]
                        == Route(waypoints=case["waypoints"]).path(board.spec["ends"]),
                        "saved coordinates",
                    )
                geometry = measure(grade, merged, view)
                result = compare(case, grade, geometry)
                rows.append(
                    dict(
                        id=case["id"],
                        task=task,
                        expected=case["expected"],
                        map=case.get("map"),
                        geometry=geometry,
                        grade=grade,
                        **result,
                    )
                )
                print(
                    case["id"],
                    grade["outcome"],
                    result["verdict"],
                    result["map_error"] or "",
                    flush=True,
                )
    return dict(
        protocol="copperloop-grader-audit-0.9.3",
        kicad=kicad_version(),
        cases_sha256=sha256(compact(cases).encode()).hexdigest(),
        boards=cards,
        counts=summarize(rows),
        rows=rows,
    )


def run(out, cache, check):
    if out.exists():
        raise ValueError("Choose a fresh native audit output file")
    baseline = json.loads(check.read_bytes()) if check else None
    data = audit(cache)
    out.parent.mkdir(parents=True, exist_ok=True)
    write(out, data)
    print(compact(data["counts"]))
    if baseline is not None:
        require(data == baseline, "native audit differs from archive")
    return int(any(r["verdict"] != "match" or r["map_error"] for r in data["rows"]))
