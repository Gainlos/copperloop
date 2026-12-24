"""Separate task completion, recovery and negative controls. Use final artifacts only."""

from statistics import fmean

from ..planning.dataset import OpenCase
from ..real.dataset import RealCase
from .dataset import Case


def result_row(
    case: Case | RealCase | OpenCase, budget: int, outcome: dict | None, *, error: str | None = None
) -> dict:
    attempts = outcome["attempts"] if outcome else []
    last = attempts[-1]["grade"] if attempts else None
    if error:
        status = "error"
    elif not last:
        raise ValueError("No grade or execution error supplied")
    elif case.control:
        plans = case.task().plans
        tried = {type(plans[0]).model_validate(a["plan"]) for a in attempts}
        if isinstance(case, RealCase):
            exhausted = tried == set(plans) and all(
                set(a["failed_checks"]) == {"drc_clean", "locality"}
                and a["grade"]["unconnected"] == 1
                and a["grade"]["errors"] == 0
                for a in attempts
            )
        else:
            exhausted = tried == set(plans) and all(
                a["failed_checks"] == ["minimum_coverage"] for a in attempts
            )
        if any(a["grade"]["passed"] for a in attempts):
            status = "unexpected_pass"
        else:
            status = "exhausted" if exhausted else "inconclusive"
    else:
        status = "passed" if last["passed"] else "failed"
    return {
        "id": case.id,
        **({"operation": case.action} if isinstance(case, RealCase) else {}),
        **(
            {"objective": case.objective.model_dump(mode="json")}
            if isinstance(case, OpenCase)
            else {}
        ),
        "layout": case.layout,
        "category": case.category,
        "target_pct": case.target,
        "budget": budget,
        "status": status,
        "error": error,
        "score": last["score"] if last and not error else 0,
        "first_pass": attempts[0]["grade"]["passed"] if attempts else None,
        "attempts": [
            {
                **(
                    {"failed_checks": a["failed_checks"]}
                    if isinstance(case, (RealCase, OpenCase))
                    else {}
                ),
                **(
                    {
                        "region": a["plan"]["region"],
                        "connected_mm2": a["grade"]["connected_mm2"],
                        "via_gap_mm": a["grade"].get("via_gap_mm"),
                    }
                    if isinstance(case, OpenCase)
                    else {}
                ),
                "layer": a["plan"]["layer"],
                "clearance_mm": a["plan"]["clearance_mm"],
                "coverage_pct": a["grade"]["coverage_pct"],
                "score": a["grade"]["score"],
                "passed": a["grade"]["passed"],
            }
            for a in attempts
        ],
        "usage": outcome["usage"] if outcome else None,
    }


def percent(num, denom):
    return round(100 * num / denom, 2) if denom else None


def aggregate(rows: list[dict]) -> dict:
    tasks = [r for r in rows if r["category"] != "control"]
    controls = [r for r in rows if r["category"] == "control"]
    opportunities = [r for r in tasks if r["first_pass"] is False and r["budget"] > 1]
    recovered = sum(r["status"] == "passed" for r in opportunities)
    first = sum(r["first_pass"] is True for r in tasks)
    passed = sum(r["status"] == "passed" for r in tasks)
    usages = [r["usage"] for r in rows if r["usage"]]
    return {
        "tasks": len(tasks),
        "passed": passed,
        "success_pct": percent(passed, len(tasks)),
        "first_passed": first,
        "first_pass_pct": percent(first, len(tasks)),
        "mean_score": round(fmean(r["score"] for r in tasks), 2) if tasks else None,
        "recovered": recovered,
        "recovery_opportunities": len(opportunities),
        "recovery_pct": percent(recovered, len(opportunities)),
        "controls": len(controls),
        "exhausted": sum(r["status"] == "exhausted" for r in controls),
        "unexpected_passes": sum(r["status"] == "unexpected_pass" for r in controls),
        "inconclusive": sum(r["status"] == "inconclusive" for r in controls),
        "errors": sum(r["status"] == "error" for r in rows),
        "usage_observations": len(usages),
        "reported_usage": {
            k: round(sum(u[k] for u in usages), 2)
            if usages and all(u[k] is not None for u in usages)
            else None
            for k in ("requests", "tool_calls", "input_tokens", "output_tokens", "elapsed_seconds")
        },
    }
