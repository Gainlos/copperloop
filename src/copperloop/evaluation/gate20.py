"""Model-specific E14 tool admission. Verify the evidence again at dispatch time."""

import json
import time
from hashlib import sha256
from pathlib import Path

from ..eco.runner import write
from ..rededa import RedEDA
from . import calibration, matrix
from .probe import probe
from .session import LIMITS

PROTOCOL = "copperloop-eval-0.9.2"
BUDGET = {**LIMITS, "output_per_request": 20000, "timeout_s": 360}
SHARED = {"http_401", "http_403", "http_429", "missing_api_key"}


def design(tasks):
    plan = matrix.calibrated(tasks, cohort="core4")
    plan.update(protocol=PROTOCOL, limits=BUDGET.copy())
    for name in (
        "gate20.py",
        "probe.py",
        "calibration.py",
        "circuits.py",
        "breaker.py",
        "turns.py",
        "isolated.py",
        "../rededa.py",
    ):
        data = (Path(__file__).parent / name).read_bytes()
        plan["source"][name] = sha256(data.replace(b"\r\n", b"\n")).hexdigest()
    return plan


def manifest():
    plan = design(["E14"])
    matrix.check_catalog(plan)
    return dict(
        plan=plan,
        tools=["inspect_window", "propose_route"],
        probe_format="maps_then_instruction",
        ttl_s=calibration.TTL,
    )


def matches(cfg, row, logs, view):
    return calibration._matches(cfg, row, logs, view, max_tokens=BUDGET["output_per_request"])


def decision(plan, completed, results):
    summary = calibration.receipt(plan, completed, results)
    shared = any(row["error"] in SHARED for row, _ in results)
    admitted = [] if shared else [row["model"] for row, _ in results if row["passed"]]
    summary.update(admitted=admitted, eligible=bool(admitted))
    return summary


async def preflight(root, cache):
    plan = manifest()
    root.mkdir(parents=True)
    write(root / "plan.json", plan)
    view = calibration._view(cache)
    results = []
    for i, cfg in enumerate(plan["plan"]["models"], 1):
        client = RedEDA(cfg["model"], cfg["reasoning_effort"], audit_log=root / f"{i}.jsonl")
        row = await probe(
            client,
            view,
            instruction_last=True,
            max_tokens=BUDGET["output_per_request"],
            timeout=BUDGET["timeout_s"],
        )
        logs = calibration._logs(root, i)
        if row["passed"] and not matches(cfg, row, logs, view):
            row.update(passed=False, error="incomplete_transport_evidence")
        write(root / f"{i}.json", row)
        results.append((row, logs))
        print(cfg["model"], "OK" if row["passed"] else row["error"], flush=True)
        if row["error"] in SHARED:
            break
    summary = decision(plan, time.time(), results)
    write(root / "summary.json", summary)
    return summary["eligible"]


def verify(root, cache):
    if root is None:
        raise ValueError("Live run requires --preflight")
    plan = manifest()
    try:
        summary = json.loads((root / "summary.json").read_bytes())
        completed = summary["completed"]
        if not (
            summary["eligible"] is True
            and 0 <= time.time() - completed < calibration.TTL
            and json.loads((root / "plan.json").read_bytes()) == plan
        ):
            raise ValueError("Expired, failed or mismatched preflight")
        view = calibration._view(cache)
        results = []
        for i, cfg in enumerate(plan["plan"]["models"], 1):
            row = json.loads((root / f"{i}.json").read_bytes())
            logs = calibration._logs(root, i)
            if row["passed"] and not matches(cfg, row, logs, view):
                raise ValueError("Missing or invalid E14 tool evidence")
            results.append((row, logs))
        if summary != decision(plan, completed, results):
            raise ValueError("Mismatched admission decision")
        return summary
    except (OSError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("Invalid preflight evidence") from exc
