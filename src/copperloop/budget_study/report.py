"""Re-audit the published evidence without access to any private products."""

import math
import re
from collections import Counter
from pathlib import Path

from ..blind import kit
from ..blind.workorder import canonical, digest, parse
from ..blind_study import driver, protocol
from ..blind_study import report as previous
from ..blind_study.report import require
from . import diagnostic, probe, score, stats, study

PUBLIC = ("admission.json", "plan.json", "legacy.json", "audit.json", "summary.json", "replay.json")


def commitments(archive):
    return {name: digest((archive / name).read_bytes()) for name in PUBLIC}


def check_diagnostics(receipt, raw):
    require(
        receipt["source"] == digest(raw)
        and receipt["scoring_effect"] == "none"
        and receipt["engines"] == {"kicad": "10.0.8", "ngspice": "44.2"}
        and receipt["implementation"] == digest(Path(diagnostic.__file__).read_bytes()),
        "diagnostic_identity",
    )
    expected = [
        r["id"] for r in parse(raw)["trials"] if r["native"] and r["status"] == "runtime_error"
    ]
    require([r["id"] for r in receipt["items"]] == expected, "diagnostic_coverage")
    for item in receipt["items"]:
        d = item["diagnostic"]
        if d is None:
            continue
        require(
            d["repeated"] is True
            and [m["ohms"] for m in d["checks"]]
            == (list(diagnostic.SHUNTS) if d["dc_floating"] and d["singular"] else []),
            "sensitivity_set",
        )
        for m in d["checks"]:
            if m["clean"]:
                require(
                    m["points"] > 0
                    and 0 <= m["outside"] <= m["points"]
                    and 0 <= m["crossings"] <= m["points"]
                    and 0 <= m["max_abs_delta"] < math.inf,
                    "sensitivity_metrics",
                )


def reconcile(data, plan):
    require(
        data["protocol"] == study.PROTOCOL
        and data["models"] == plan["models"]
        and data["plan"] == digest(canonical(plan)),
        "plan",
    )
    rows = data["trials"]
    sessions = []
    shared = any(e["http"] in probe.SHARED for row in rows for e in row["events"])
    for row in rows:
        raw = {k: v for k, v in row.items() if k not in ("participant", "native")}
        raw["status"] = row["participant"]
        reason = driver.stopped([s for s in sessions if s["arm"] == raw["arm"]], raw["arm"])
        if raw["status"] == "unrun":
            require(
                not row["events"]
                and (
                    row["reason"] == "shared_http" and shared or reason and reason == row["reason"]
                ),
                "breaker",
            )
        else:
            require(not reason, "continued_after_breaker")
        sessions.append(raw)
        if raw["status"] == "delivered":
            require(
                raw["reason"] is None
                and set(row["submitted"]) == set(kit.FILES)
                and all(re.fullmatch("[0-9a-f]{64}", v) for v in row["submitted"].values())
                and row["native"]
                and row["status"] == previous.native_status(row["native"]),
                "native_verdict",
            )
        else:
            require(row["native"] is None and row["status"] == raw["status"], "false_credit")
        for e in row["events"]:
            require(
                set(e)
                <= {"http", "tokens", "action", "limit", "stop", "feedback_sha256", "design_sha256"}
                and e["action"] in (None, "preview_design", "submit_design"),
                "event_fields",
            )
    require(digest(canonical(score.identities(sessions, plan))) == data["closure"], "session_seal")
    require(all(data[k] == v for k, v in stats.summarize(rows).items()), "statistics")


def analysis(rows):
    output = []
    for cap in probe.CAPS:
        group = [r for r in rows if r["cap"] == cap]
        outcomes = Counter(r["reason"] or r["status"] for r in group)
        output.append(
            dict(
                cap=cap,
                outcomes=dict(outcomes),
                native_errors=sum(
                    r["native"] is not None and r["status"] == "runtime_error" for r in group
                ),
                over_20k=sum((r["output_tokens"] or 0) > 20000 for r in group),
                over_40k=sum((r["output_tokens"] or 0) > 40000 for r in group),
                **previous.receipt_cost(group),
            )
        )
    return output


def comparisons(rows):
    by_slot = {(r["arm"], r["product"], r["repeat"], r["cap"]): r for r in rows}
    results = []
    for low, high in stats.CAP_PAIRS:
        matched = []
        for (model, product, number, cap), left in by_slot.items():
            if cap != low or left["status"] == "unrun":
                continue
            right = by_slot[model, product, number, high]
            if right["status"] != "unrun":
                matched.append((left, right))
        won = [r for left, r in matched if left["status"] != "pass" and r["status"] == "pass"]
        losses = sum(left["status"] == "pass" and r["status"] != "pass" for left, r in matched)
        results.append(
            dict(
                left=low,
                right=high,
                n=len(matched),
                wins=len(won),
                losses=losses,
                ties=len(matched) - len(won) - losses,
                wins_over_lower_cap=sum(r["output_tokens"] > low for r in won),
            )
        )
    return results


def load(lock, archive):
    plan = study.frozen(lock, archive)
    require(
        parse((archive / "results.lock").read_bytes()) == commitments(archive), "archive_digest"
    )
    parent = archive.parent / "v34"
    prior = previous.load(parent, lock)
    raw = (archive / "summary.json").read_bytes()
    data = parse(raw)
    reconcile(data, plan)
    legacy = parse((archive / "legacy.json").read_bytes())
    current = parse((archive / "audit.json").read_bytes())
    check_diagnostics(legacy, (parent / "summary.json").read_bytes())
    check_diagnostics(current, raw)
    replay = parse((archive / "replay.json").read_bytes())
    require(
        replay
        == {
            "native_summaries": [digest(raw)] * 2,
            "diagnostics": [digest(canonical(current))] * 2,
            "legacy_diagnostics": [digest(canonical(legacy))] * 2,
        },
        "replay_mismatch",
    )
    controls = [g for g in prior["groups"] if g["arm"] in protocol.BASELINES]
    return data | dict(
        legacy=legacy,
        audit=current,
        usage=analysis(data["trials"]),
        shared_controls=controls,
        comparisons=comparisons(data["trials"]),
    )


def render(data, out):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    require(template.count("__DATA__") == 1, "template")
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("x", encoding="utf8") as stream:
        stream.write(template.replace("__DATA__", canonical(data).decode().replace("<", "\\u003c")))
