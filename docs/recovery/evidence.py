"""Check the paired archive without KiCad and derive the offline report."""

import json
from math import isfinite
from pathlib import Path
from statistics import mean

from copperloop.placement.dataset import LIMIT, Plan, TradeGoal
from copperloop.placement.memory import identity
from copperloop.placement.repair import NEAR
from copperloop.placement.search import BEAM
from copperloop.placement.study import save
from copperloop.placement.study_verify import LEGAL, measurements
from copperloop.placement.trade import TARGET, evaluate

MODES = ("baseline", "recovery")


def check_trial(row, view):
    attempts = row["attempts"]
    if (
        not isinstance(attempts, list)
        or len(attempts) > LIMIT
        or (not attempts and not row["error"])
    ):
        raise ValueError("Invalid submission count")
    if row["error"] is not None and (
        not isinstance(row["error"], str) or not row["error"].isidentifier()
    ):
        raise ValueError("Invalid trial error")
    usage = row["usage"]
    for k in ("requests", "tool_calls", "input_tokens", "output_tokens"):
        if type(usage[k]) is not int or usage[k] < 0:
            raise ValueError("Invalid usage")
    if not isfinite(usage["elapsed_seconds"]) or usage["elapsed_seconds"] < 0:
        raise ValueError("Invalid elapsed time")
    seen = set()
    grades = []
    quality = []
    for i, a in enumerate(attempts):
        plan = Plan.model_validate(a["plan"])
        if (
            sorted(p.ref for p in plan.placements) != sorted(view["moving"])
            or identity(plan) in seen
        ):
            raise ValueError("Unexpected or repeated layout")
        seen.add(identity(plan))
        TradeGoal.model_validate(a["goal"]).check(view["moving"])
        checks = a["checks"]
        measurements(checks, a["raw"])
        trade = view["trade"]
        grade = evaluate(
            dict(raw=a["raw"]), trade["profile"], all(checks.values()), trade["zero_full"]
        )
        score = grade["scores"][trade["profile"]]
        if a["score"] != score or (score >= TARGET and i != len(attempts) - 1):
            raise ValueError("Score mismatch or continuation after pass")
        grades.append((all(checks.values()), score, all(checks[k] for k in LEGAL)))
        faults = a["faults"]
        if bool(faults) == grade["feasible"]:
            raise ValueError("Inconsistent failure classification")
        quality.append((*grades[-1], -sum(f["kind"] == "blocked" for f in faults), -len(faults)))
        repair = a["repair"]
        if not (row["mode"] == "recovery" and i):
            if repair is not None:
                raise ValueError("Unexpected recovery")
            continue
        anchor = repair["anchor"]
        best = max(range(i), key=quality.__getitem__)
        feasible, previous, _ = grades[best]
        near = feasible and TARGET - previous <= NEAR
        kind = "refine" if near else "rebalance" if feasible else "reroute"
        risk = any(
            f["kind"] in {"blocked", "length"} for prev in attempts[:i] for f in prev["faults"]
        )
        if (
            type(anchor) is not int
            or anchor != best + 1
            or repair["kind"] != kind
            or repair["issues"] != attempts[best]["faults"]
            or repair["route_risk"] is not risk
            or repair["backtrack"] is not (anchor != i)
            or repair["remaining"] != LIMIT - i
        ):
            raise ValueError("Invalid recovery anchor")
        primary = repair["kind"] == "refine"
        width = (32 if i == 1 else 20) if primary else (28 if i == 1 else 16)
        branches = repair["branches"]
        if (
            repair["widths"] != [width, BEAM - width]
            or [b["beam"] for b in branches] != repair["widths"]
            or [b["branch"] for b in branches] != ["local" if primary else "access", "restart"]
        ):
            raise ValueError("Invalid recovery budget")
        options = []
        for branch in branches:
            TradeGoal.model_validate(branch["goal"]).check(view["moving"])
            if len(branch["options"]) > LIMIT:
                raise ValueError("Too many proposals")
            for j, c in enumerate(branch["options"], 1):
                merit = c["proxy"] - (10 if repair["route_risk"] else 3) * c["access"]
                if branch["branch"] == "local" and c["proxy"] >= TARGET:
                    merit += 8
                if round(merit, 4) != c["merit"]:
                    raise ValueError("Inconsistent proposal")
                options.append(((c["excess"], -c["merit"]), branch["branch"], j))
        _, name, position = min(options, key=lambda c: c[0])
        if repair["chosen"] != name or repair["position"] != position:
            raise ValueError("Incorrect proposal selection")
    winner = max(range(len(grades)), key=grades.__getitem__) if grades else None
    score = 0 if row["error"] else grades[winner][1]
    if (
        row.get("selected") != (None if winner is None else winner + 1)
        or row["legal"] is not bool(not row["error"] and winner is not None and grades[winner][2])
        or row["score"] != score
        or row["passed"] is not (score >= TARGET)
    ):
        raise ValueError("Inconsistent retained result")


def validate(data, plan):
    try:
        from experiment import fixtures

        files = fixtures()
        if data["protocol"] != plan or set(data["trials"]) != set(plan["cases"]):
            raise ValueError("Unrecognized protocol or incomplete task list")
        for k, spec in plan["cases"].items():
            view = json.loads(files[k].read_bytes())["observation"]
            expected = [
                (i, j, m)
                for i, order in enumerate(spec["orders"], 1)
                for j, m in enumerate(order, 1)
            ]
            rows = data["trials"][k]
            if len(rows) != len(expected):
                raise ValueError("Incomplete paired trials")
            for row, key in zip(rows, expected, strict=True):
                if row["case"] != k or (row["repeat"], row["position"], row["mode"]) != key:
                    raise ValueError("Incorrect pairing or order")
                check_trial(row, view)
    except (IndexError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed experiment data") from exc


def stats(rows):
    return dict(
        n=len(rows),
        passed=sum(r["passed"] for r in rows),
        score=round(mean(r["score"] for r in rows), 4) if rows else None,
        first=sum(bool(r["attempts"] and r["attempts"][0]["score"] >= TARGET) for r in rows),
        rescued=sum(len(r["attempts"]) > 1 and r["passed"] for r in rows),
        earlier=sum(r.get("selected", len(r["attempts"])) < len(r["attempts"]) for r in rows),
        backtracked=sum(
            any(a["repair"] and a["repair"]["backtrack"] for a in r["attempts"]) for r in rows
        ),
        errors=sum(r["error"] is not None for r in rows),
        attempts=sum(len(r["attempts"]) for r in rows),
        tokens=sum(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows),
        seconds=round(sum(r["usage"]["elapsed_seconds"] for r in rows), 2),
    )


def group(pairs):
    matched = [
        (a, b)
        for a, b in pairs
        if a["attempts"]
        and b["attempts"]
        and a["attempts"][0]["plan"] == b["attempts"][0]["plan"]
        and max(a["attempts"][0]["score"], b["attempts"][0]["score"]) < TARGET
    ]
    return dict(
        **{m: stats([pair[i] for pair in pairs]) for i, m in enumerate(MODES)},
        gains=sum(not a["passed"] and b["passed"] for a, b in pairs),
        losses=sum(a["passed"] and not b["passed"] for a, b in pairs),
        matched=dict(
            n=len(matched),
            baseline=sum(a["passed"] for a, b in matched),
            recovery=sum(b["passed"] for a, b in matched),
        ),
    )


def analyze(data):
    subsets = {k: [] for k in ("hard", "regression", "additional")}
    for k, spec in data["protocol"]["cases"].items():
        rows = data["trials"][k]
        pairs = [
            tuple(sorted(rows[i : i + 2], key=lambda r: r["mode"])) for i in range(0, len(rows), 2)
        ]
        subsets[k] = pairs
        if spec["split"] != "additional":
            subsets["regression"].append(pairs[0])
        if spec["split"] != "other":
            subsets[spec["split"]].extend(pairs)
    return {k: group(p) for k, p in subsets.items()}


def render(root, data, plan):
    validate(data, plan)
    statistics = analyze(data)
    save(root / "statistics.json", statistics)
    from experiment import fixtures

    views = {k: json.loads(p.read_bytes())["observation"] for k, p in fixtures().items()}
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    payload = json.dumps(
        dict(**data, statistics=statistics, views=views), ensure_ascii=False, separators=(",", ":")
    )
    path = root / "index.html"
    path.write_text(template.replace("__DATA__", payload.replace("<", "\\u003c")), encoding="utf-8")
    print(f"Report: {path.resolve().as_uri()}")
