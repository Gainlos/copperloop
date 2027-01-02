"""Reconcile same-draft interventions using saved measurements and sealed inputs."""

import math
import re
from collections import Counter
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..expansion import audit as expansion_audit
from ..expansion import physical, reviewed
from ..functional.calibration import TARGET
from ..suite.pack import require
from . import exercise, native, review

FILES = ("lock.json", "closure.json", "measurements.json", "summary.json")


def seconds(t):
    return type(t) in (int, float) and math.isfinite(t) and t >= 0


def gates(result):
    return [k for k, v in result.items() if not v]


def supply(data):
    raw = data["input"].encode()
    patch = physical.parse(raw)
    require(digest(raw) == data["submitted"], "wrong_patch")
    rec = data["record"]
    # Check physical gate consistency, parsed devices and all first-pass probes.
    expansion_audit.point(data["submitted"], patch, rec)
    score = reviewed.refine(rec, data["submitted"], data["probes"])
    project = score["physical"]
    measured = score["electrical"]
    purchase = score["purchase"]
    checks = project["gates"]
    failing = gates(checks)
    if measured:
        failing += gates(measured["gates"])
        if purchase["shortage"]:
            failing.append("stock")
        if not purchase["within_budget"]:
            failing.append("budget")
    inspection = dict(
        physical=checks,
        added_mm=project["added_mm"],
        measurements=measured["probes"] if measured else 0,
        electrical=measured["gates"] if measured else None,
        worst=measured["limiting"] if measured else None,
        unit_cents=purchase["cents"] if purchase else None,
        saved_sha256=project["saved_sha256"],
        parts=patch.get("bom", {}),
        tap=patch["netlist"]["R3"][0] if patch else None,
        refined=len(score["probes"]),
        unstable=len(score["unstable"]),
    )
    return {"patch.json": raw}, dict(
        status=score["status"], passed=score["passed"], failed=failing, **inspection
    )


def indicator(data):
    result = native.read_lots(data)
    summary = {k: result[k] for k in ("status", "passed", "failed", "measurements", "purchase")}
    summary["lots"] = {
        key: {
            k: v
            for k, v in board.items()
            if k in {"sku", "angle", "coverage", "gates", "peak_a", "on_margin"}
        }
        for key, board in result["boards"].items()
    }
    summary["saved_sha256"] = {k: r["saved_sha256"] for k, r in data["record"].items()}
    return {k: v.encode("ascii") for k, v in data["input"].items()}, summary


def score(item, record, entry):
    require(seconds(record["native_seconds"]), "engine_duration")
    data = record["data"]
    if data == {"issue": "runtime_error"}:
        return dict(status="runtime_error", passed=None, failed=[], measurements=0)
    raw, result = supply(data) if item.startswith("P01/") else indicator(data)
    require(review.fingerprint(raw) == entry["input_sha256"], "submission_drift")
    return result


def calculate(closed, readings):
    require(canonical(closed["plan"]) == canonical(exercise.contract()), "experiment_plan")
    require(
        readings["engines"] == TARGET and readings["closure"] == digest(canonical(closed)),
        "session_lock",
    )
    inputs = closed["inputs"]
    names = {f"{k}/{n}" for k, variants in exercise.DRAFTS.items() for n in variants}
    require(set(inputs) == set(readings["records"]) == names, "draft_roster")
    require(
        set(closed["search_seconds"]) == set(exercise.DRAFTS)
        and all(seconds(t) for t in closed["search_seconds"].values()),
        "proposal_time",
    )
    evidence = {}
    for item in sorted(names):
        entry = inputs[item]
        check = entry["check"]
        require(
            all(
                re.fullmatch("[0-9a-f]{64}", k)
                for k in (entry["project_sha256"], entry["input_sha256"], check["sha256"])
            ),
            "invalid_commitment",
        )
        require(check["status"] == ("issues" if check["issues"] else "clean"), "public_status")
        native_data = readings["records"][item]
        verification = score(item, native_data, entry)
        evidence[item] = entry | dict(
            native=verification, native_seconds=native_data["native_seconds"]
        )
    trials = []
    for row, expected in zip(closed["trials"], exercise.arms(), strict=True):
        key, name, action, policy = expected
        require(
            expected == tuple(row[k] for k in ("task", "draft", "candidate", "policy")),
            "wrong_pair",
        )
        first = evidence[f"{key}/{name}"]
        new = evidence[f"{key}/{action}"]
        adopt = (
            first["project_sha256"] != new["project_sha256"] and new["check"]["status"] == "clean"
        )
        final = new if adopt else first
        require(
            row["outcome"] == ("adopted" if adopt else "blocked")
            and row["export_sha256"] == final["project_sha256"]
            and row["rolled_back"] is adopt
            and seconds(row["review_seconds"])
            and (seconds(row["rollback_seconds"]) if adopt else row["rollback_seconds"] is None),
            "decision_receipt",
        )
        a, b, c = (x["native"]["passed"] for x in (first, new, final))
        trials.append(
            row
            | dict(
                before=a,
                proposal=b,
                final=c,
                repaired=a is False and c is True,
                regressed=a is True and c is False,
                prevented=a is True and b is False and not adopt,
            )
        )
    totals = {}
    for key in exercise.DRAFTS:
        group = [r for r in trials if r["task"] == key and r["policy"] == "search"]
        totals[key] = dict(
            drafts=len(group),
            initial_pass=sum(r["before"] is True for r in group),
            final_pass=sum(r["final"] is True for r in group),
            unresolved=sum(r["before"] is None or r["final"] is None for r in group),
            repaired=sum(r["repaired"] for r in group),
            regressed=sum(r["regressed"] for r in group),
            rollbacks=sum(r["rolled_back"] for r in group),
            outcomes=dict(Counter(r["outcome"] for r in group)),
        )
    adverse = [r for r in trials if r["policy"] == "safety"]
    totals["safety"] = dict(
        cases=len(adverse),
        prevented=sum(r["prevented"] for r in adverse),
        unresolved=sum(r["proposal"] is None for r in adverse),
    )
    return dict(
        totals=totals, evidence=evidence, trials=trials, search_seconds=closed["search_seconds"]
    )


def policy(folder, closed):
    return dict(
        closure=digest(canonical(closed)),
        plan=digest((folder / "PLAN.md").read_bytes()),
        native=digest(Path(native.__file__).read_bytes()),
    )


def load(folder):
    files = {k: (folder / k).read_bytes() for k in FILES}
    require(
        (folder / "results.lock").read_bytes()
        == canonical({k: digest(v) for k, v in files.items()}),
        "archive_changed",
    )
    closed = parse(files["closure.json"])
    require(files["lock.json"] == canonical(policy(folder, closed)), "protocol_changed")
    result = calculate(closed, parse(files["measurements.json"]))
    require(canonical(result) == files["summary.json"], "replay_changed")
    return result


def render(data, out):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    require(template.count("__DATA__") == 1, "template")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8") as stream:
        stream.write(template.replace("__DATA__", canonical(data).decode().replace("<", "\\u003c")))
