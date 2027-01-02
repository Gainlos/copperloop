"""Reassess two external comparisons without altering prior scores."""

import math
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..dockdiag import evidence
from ..docking import archive as previous
from ..docking import contract, delivery
from ..revision import core
from ..transferlab.contract import need
from . import changecheck, choose, storage

POLICY = "cd81edc146c4d5eedfd851695281abd784dfb3ff7d315846bbfb937a3594816e"
RESULT = "dabf82b5599d903827c2c5e984ed3c3254f54852af2dbea9fef6ce8c62982e1e"


def selected(order):
    s = order["summary"]
    counts = s["histogram"]
    need(
        s["rows"] == s["eligible"] + sum(s["rejected"].values())
        and s["combinations"] == math.comb(s["eligible"] + 2, 3)
        and sum(counts.values()) == s["feasible"] <= s["combinations"] - s["outside"]
        and counts["1"] == 1,
        "catalogue",
    )
    members = order["items"]
    need(set(members) == set(choose.SLOTS) and order["action"] == "change", "choice")
    need(all(p["um"] <= 1800 and p["mv"] >= 4200 for p in members.values()), "land")
    changed = {k: v["mpn"] for k, v in members.items() if v["mpn"] != choose.CURRENT}
    need(order["replacement"] == changed == {"C2": "CL31A107MQHNNNE"}, "substitution")
    device = dict(pf=1000000, ppm=100000)
    metrics = choose.metrics(list(members.values()), device)
    old = choose.metrics([dict(pf=22000000, ppm=100000)] * 3, device)
    need(
        contract.pin(order["metrics"]) == contract.pin(metrics)
        and contract.pin(s["original"]) == contract.pin(old)
        and metrics["within"]
        and not old["within"],
        "limits",
    )


def pinned(folder):
    policy = core._read_record(folder / "protocol.json")
    need(
        contract.pin(policy) == POLICY
        and digest((folder / "PLAN.md").read_bytes()) == policy["plan"],
        "protocol",
    )
    base, prior = previous.load(folder.parent / "v72")
    evidence.load(folder.parent / "v73")
    need(
        policy["prior"] == previous.RESULT and policy["diagnostic"] == evidence.RESULT, "diagnosis"
    )
    for name, stamp in policy["modules"].items():
        need(digest((Path(__file__).parent / (name + ".py")).read_bytes()) == stamp, "module")
    build = policy["build"]
    selected(build["selection"])
    need(
        policy["repetitions"]
        == [dict(build=contract.pin(build), spice=contract.pin(policy["spice"]))] * 2,
        "preflight",
    )
    need(
        build["checks"] == base["checks"]
        and build["selection"]["source"] == base["visible"]["/app/given/parts/capacitors.csv"],
        "native",
    )
    return policy, base, prior["readback"]["copper_sha256"]


def verify(old, new, policy, base, stamp):
    before = previous.project(old, base)

    def load(folder, receipt):
        need(
            folder.is_dir()
            and not folder.is_symlink()
            and {f.name for f in folder.iterdir()} == set(delivery.NAMES),
            "files",
        )
        content = {}
        for row in receipt["files"]:
            p = folder / row["name"]
            need(
                p.is_file()
                and not p.is_symlink()
                and p.stat().st_nlink == 1
                and p.stat().st_size == row["size"],
                "entry",
            )
            with p.open("rb") as f:
                blob = f.read(row["size"] + 1)
            need(digest(blob) == row["sha256"], "binding")
            content[p.name] = blob
        return content

    result = changecheck.verify(
        load(old, base["receipt"]),
        load(new, policy["build"]["receipt"]),
        policy["build"]["selection"]["replacement"],
    )
    need(result["copper_sha256"] == stamp == before["copper_sha256"], "physical")
    return result


def compare_one(row, policy, stamp, diagnostics):
    try:
        need(
            row.keys() == {"policy", "batch", "runs", "inspection", "tools"}
            and row["policy"] == POLICY
            and row["tools"] == previous.TOOLS
            and type(row["batch"]) is int
            and row["batch"] in (1, 2),
            "batch",
        )
        expected = dict(
            changes={
                "C2": dict(
                    before=choose.CURRENT, after=policy["build"]["selection"]["replacement"]["C2"]
                )
            },
            copper_sha256=stamp,
            note_removed=True,
            passed=True,
        )
        need(contract.pin(row["inspection"]) == contract.pin(expected), "change")
        order = policy["orders"][row["batch"] - 1]
        need([x["key"] for x in row["runs"]] == order, "trial_order")
        got = {}
        for item in row["runs"]:
            key = item["key"]
            evidence.row(dict(item, key="scratch-" + key), diagnostics)
            got[key] = item["reward"]
        calibrated = got["noop"] == 0 and got["reference"] == 1
        usable = calibrated and None not in got.values()
        return dict(
            batch=row["batch"],
            calibrated=calibrated,
            valid=usable,
            scores=got,
            observed=sum(x is not None for x in got.values()),
            delta=round(got["modified"] - got["original"], 9) if usable else None,
        )
    except (TypeError, KeyError, AttributeError, IndexError, RecursionError) as exc:
        raise ValueError("trial") from exc


def summary(rows, folder):
    policy, base, stamp = pinned(folder)
    diagnostics = evidence.pinned(folder.parent / "v73")
    trials = [compare_one(x, policy, stamp, diagnostics) for x in rows]
    need([t["batch"] for t in trials] == [1, 2], "duplicates")
    held = all(t["valid"] for t in trials)
    return dict(
        trials=trials,
        changes=policy["build"]["selection"]["replacement"],
        valid=held,
        repeated_scores=held and trials[0]["scores"] == trials[1]["scores"],
        voltage=storage.report(policy["build"]["selection"], policy["spice"]),
        decisions=policy["build"]["selection"]["summary"],
        single_public_product=True,
        unique_layouts=1,
        agent_trials=0,
    )


def batch(folder, root):
    policy, _, stamp = pinned(folder)
    raw = core._read_record(root / "batch.json")
    diagnostics = evidence.pinned(folder.parent / "v73")
    compare_one(raw, policy, stamp, diagnostics)
    need(
        (root / "start.json").read_bytes()
        == canonical({k: v for k, v in raw.items() if k != "runs"}),
        "start",
    )
    for item in raw["runs"]:
        need((root / (item["key"] + ".json")).read_bytes() == canonical(item), "item")
    return raw


def load(folder):
    data = core._read_record(folder / "results.json")
    need(contract.pin(data) == RESULT, "results")
    need(
        contract.pin(summary(data["batches"], folder)) == contract.pin(data["summary"]),
        "assessment",
    )
    from . import bias

    need(data["reducer"] == digest(Path(bias.__file__).read_bytes()), "plot_parser")
    need(
        contract.pin(data["estimates"]) == contract.pin(bias.sensitivity(data["curves"])),
        "estimate",
    )
    return data
