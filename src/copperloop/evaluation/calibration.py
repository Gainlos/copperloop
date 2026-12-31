"""Require matching, fresh two-turn MCP traces before a live study."""

import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from ..eco.runner import write
from ..rededa import RedEDA
from .probe import MAX_TOKENS, TIMEOUT_S, probe
from .registry import prepare
from .spatial import inspect, public, solve

TTL = 3600


class Client(RedEDA):
    """Apply the calibrated ceiling at the provider boundary, keeping v0.9.0 frozen."""

    def complete(self, messages, *, max_tokens, timeout):
        return super().complete(messages, max_tokens=MAX_TOKENS, timeout=min(timeout, TIMEOUT_S))


def configs(models=None):
    from .matrix import MODELS

    return [
        Client(name, "provider_default").manifest()
        for name in (MODELS if models is None else models)
    ]


def manifest(*, cohort=None):
    from .matrix import calibrated, check_catalog

    selected = calibrated(["E14"], cohort=cohort)
    check_catalog(selected)
    result = dict(plan=selected, tools=["inspect_window", "propose_route"], ttl_s=TTL)
    if cohort:
        result["probe_format"] = "maps_then_instruction"
    return result


def _view(cache):
    with TemporaryDirectory() as tmp:
        return public(prepare("E14", Path(tmp), cache))


def _logs(root, i):
    path = root / f"{i}.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _matches(cfg, row, logs, view, *, max_tokens=MAX_TOKENS):
    if row["passed"] is not True or row["error"] is not None:
        return False
    if any(row[key] != value for key, value in cfg.items()):
        return False
    if len(logs) != 2 or len(row["events"]) != 2:
        return False
    expected = [
        ("inspect_window", {"area": "both"}, inspect(view, "both")),
        ("propose_route", {}, {"waypoints": solve(view)}),
    ]
    for event, log, actual in zip(row["events"], logs, expected, strict=True):
        if (event["tool"], event["args"], event["reply"]) != actual:
            return False
        counts = [event["input_tokens"], event["output_tokens"]]
        if not all(type(n) is int and n >= 0 for n in counts) or counts[1] > max_tokens:
            return False
        if (
            log["model"] != cfg["model"]
            or log["http"] != 200
            or log["stop"] != "end_turn"
            or log["reported"] != counts
        ):
            return False
    return True


def receipt(plan, completed, results):
    """Publish allowlisted action and transport metadata only. Never authorizes execution."""
    models = plan["plan"]["models"]
    rows = []
    for cfg, (result, logs) in zip(models[: len(results)], results, strict=True):
        steps = [dict(tool=e["tool"], args=e["args"]) for e in result["events"]]
        responses = [dict(http=t["http"], stop=t["stop"], reported=t["reported"]) for t in logs]
        rows.append(
            dict(
                **cfg,
                passed=result["passed"],
                error=result["error"],
                steps=steps,
                responses=responses,
            )
        )
    passed = sum(r["passed"] for r in rows)
    return dict(
        **(
            {"cohort": plan["plan"]["cohort"], "probe_format": plan["probe_format"]}
            if "cohort" in plan["plan"]
            else {}
        ),
        protocol=plan["plan"]["protocol"],
        task="E14",
        completed=completed,
        required=len(models),
        passed=passed,
        eligible=passed == len(models),
        limits=plan["plan"]["limits"],
        results=rows,
    )


async def run(root, cache, *, cohort=None):
    plan = manifest(cohort=cohort)
    root.mkdir(parents=True)
    write(root / "plan.json", plan)
    view = _view(cache)
    results = []
    for i, cfg in enumerate(plan["plan"]["models"], 1):
        client = Client(cfg["model"], cfg["reasoning_effort"], audit_log=root / f"{i}.jsonl")
        row = await probe(client, view, instruction_last="probe_format" in plan)
        logs = _logs(root, i)
        if row["passed"] and not _matches(cfg, row, logs, view):
            row.update(passed=False, error="incomplete_transport_evidence")
        write(root / f"{i}.json", row)
        results.append((row, logs))
        print(cfg["model"], "OK" if row["passed"] else row["error"], flush=True)
        if not row["passed"]:
            break
    completed = time.time()
    summary = receipt(plan, completed, results)
    write(root / "summary.json", summary)
    # Write the decision last. Interrupted or rejected checks cannot open the gate.
    write(root / "gate.json", dict(completed=completed, passed=summary["eligible"]))
    return summary["eligible"]


def verify(root, cache, *, cohort=None):
    """Reconstruct tool outputs from the pinned project. Never invoke a provider."""
    if root is None:
        raise ValueError("Matching preflight required")

    def require(ok):
        if not ok:
            raise ValueError("Preflight failed, expired or mismatched. Live matrix blocked.")

    try:
        gate = json.loads((root / "gate.json").read_bytes())
        require(gate["passed"] is True and 0 <= time.time() - gate["completed"] < TTL)
        plan = manifest(cohort=cohort)
        require(json.loads((root / "plan.json").read_bytes()) == plan)
        view = _view(cache)
        for i, cfg in enumerate(plan["plan"]["models"], 1):
            row = json.loads((root / f"{i}.json").read_bytes())
            require(_matches(cfg, row, _logs(root, i), view))
    except (
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError("Missing or invalid preflight evidence") from exc
