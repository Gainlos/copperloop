"""Separate the directory perturbation, simplified load step and timing diagnostics."""

import json
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..docking import archive, contract
from ..lineage.runtime import ORIGIN
from ..revision import core
from ..transferlab.contract import need
from . import electrical, transient

POLICY = "9cc368f79f314f6d8461b3136ef714b5102f60f430d0f6670e2f7d926fab5a11"
RESULT = "51e8c6b61dd60cd1617bfe97aeed8bc07d89bff4d30fae562672a1c6ab5ef8b3"


def pinned(folder):
    record = core._read_record(folder / "protocol.json")
    prior, old = archive.load(folder.parent / "v72")
    need(
        contract.pin(record) == POLICY
        and record["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "policy",
    )
    need(
        record["prior"] == archive.RESULT
        and record["base"] == archive.POLICY
        and record["strict"] == prior["receipt"]["binding_sha256"],
        "base",
    )
    need(
        old["readback"]["adc"]["lsb_ua"] == 625 and old["readback"]["adc"]["config"] == 2755,
        "transfer",
    )
    return record


def row(item, policy):
    keys = {"key", "elapsed_ms", "reward", "status"}
    need(type(item["elapsed_ms"]) is int and item["elapsed_ms"] >= 0, "time")
    if item["status"] == "scored":
        need(
            item.keys() == keys | {"pair", "hints"} and type(item["hints"]) is list, "scored_record"
        )
        prefix = json.dumps(item["hints"]) + "\n" if item["hints"] else ""
        wire = (prefix + json.dumps(item["pair"])).encode()
        value = contract.reward(wire, policy["hints"])
        need(contract.pin(value["reward"]) == contract.pin(item["reward"]), "reward")
    else:
        need(
            item.keys() == keys | {"phase"}
            and item["status"] in {"unscored", "timeout"}
            and item["reward"] is None
            and item["phase"] in {"prepare", "verifier", "reward"},
            "missing_score",
        )
        need(item["phase"] != "prepare" or item["key"].endswith("-reference"), "prepare")
    return item


def analyze(data, policy):
    try:
        need(
            set(data) == {"tools", "policy", "runs"}
            and data["tools"] == archive.TOOLS
            and data["policy"] == POLICY,
            "start",
        )
        need([r["key"] for r in data["runs"]] == policy["order"], "order")
        runs = {r["key"]: row(r, policy) for r in data["runs"]}
        modes = {}
        for mode in policy["settings"]:
            a, b, c = [runs[mode + "-" + arm] for arm in contract.ARMS]
            calibrated = a["reward"] == 0 and b["reward"] == 1
            modes[mode] = dict(
                calibrated=calibrated,
                score=c["reward"],
                status=c["status"],
                usable=calibrated and c["reward"] is not None,
                hints=c.get("hints") if c["reward"] not in (None, 0, 1) else None,
            )
        left, right = modes["default"], modes["scratch"]
        matched = left["usable"] and right["usable"]
        difference = right["score"] - left["score"] if matched else None
        return dict(
            by_mode=modes,
            comparable=matched,
            delta=difference,
            complete=sum(x["reward"] is not None for x in runs.values()),
        )
    except (KeyError, TypeError, IndexError, RecursionError, AttributeError) as exc:
        raise ValueError("diagnostic_record") from exc


def physical(spice, policy):
    need(
        set(spice) == {"binding", "decks", "measured", "engine", "image"}
        and spice["binding"] == policy["strict"]
        and spice["image"] == ORIGIN
        and spice["engine"] == "ngspice-44.2",
        "deck_binding",
    )
    need(spice["decks"] == {str(n): digest(transient.deck(n)) for n in transient.STEPS_NS}, "deck")
    rows = transient.score(spice["measured"])
    grouped = []
    for a, b in electrical.SWINGS:
        for f in electrical.FRACTION:
            x = [r for r in rows if r["old_ma"] == a and r["effective_pct"] == f]
            grouped.append(
                dict(
                    old_ma=a,
                    new_ma=b,
                    effective_pct=f,
                    within=sum(r["within"] for r in x),
                    total=len(x),
                    critical=min(x, key=lambda r: r["limit_us"])["limit_us"],
                )
            )
    return dict(
        count=len(rows),
        within=sum(x["within"] for x in rows),
        different=sum(x["disagreement"] for x in rows),
        max_step_uv=max(x["step_uv"] for x in rows),
        max_error_uv=max(x["error_uv"] for x in rows),
        outliers=sum(x["error_uv"] > 100 or x["step_uv"] > 100 for x in rows),
        groups=grouped,
    )


def sources(folder):
    return dict(
        plan=digest((folder / "ELECTRICAL.md").read_bytes()),
        modules={
            k: digest((Path(__file__).parent / (k + ".py")).read_bytes())
            for k in ("electrical", "timing", "transient")
        },
    )


def summarize(policy, paths, spice):
    return dict(
        environment=analyze(paths, policy),
        surge=physical(spice, policy),
        clock=electrical.clock(),
        budget=electrical.margin(),
    )


def load(folder):
    policy = pinned(folder)
    result = core._read_record(folder / "evidence.json")
    need(
        contract.pin(result) == RESULT and result["provenance"] == sources(folder),
        "diagnostic_lock",
    )
    need(result["replicates"] == [contract.pin(result["spice"])] * 2, "repeat")
    summary = summarize(policy, result["paths"], result["spice"])
    need(contract.pin(summary) == contract.pin(result["summary"]), "summary")
    return policy, result


def read_run(root, policy):
    data = core._read_record(root / "runs.json")
    analyze(data, policy)
    need(
        core._read_record(root / "start.json") == dict(policy=POLICY, tools=archive.TOOLS), "start"
    )
    for key, item in zip(policy["order"], data["runs"], strict=True):
        need((root / (key + ".json")).read_bytes() == canonical(item), "event")
    return data
