"""Validate sparse categorical observations without imputing missing gates."""

from pathlib import Path

from ..blind.workorder import canonical, digest
from ..dockdiag import evidence
from ..dockeco import archive
from ..docking import archive as prior
from ..docking import contract
from ..revision import core
from ..transferlab.contract import need
from . import reduce

POLICY = "cdf41dea1ed7b9c045a71e6944349f0b281c38dd984a8317d39097704f04e652"
RESULT = "626277892ede37fa13da64f3b5f764baeaa1c17fe808466ee762115dd4e6d4dd"


ORDER = ("noop", "reference", "original", "modified")


def lock(folder):
    p = core._read_record(folder / "protocol.json")
    need(contract.pin(p) == POLICY and p["order"] == list(ORDER), "policy")
    need(
        p["plan"] == digest((folder / "PLAN.md").read_bytes())
        and p["vocabulary"] == digest(Path(reduce.__file__).read_bytes()),
        "scope",
    )
    archive.load(folder.parent / "v74")
    need(p["prior"] == archive.RESULT, "parent")
    return p


def assess(raw, errors):
    need(
        raw.keys() == {"policy", "tools", "runs"}
        and raw["policy"] == POLICY
        and raw["tools"] == prior.TOOLS,
        "source",
    )
    rows = raw["runs"]
    need(type(rows) is list and len(rows) == len(ORDER), "runs")
    tested = {}
    observed = {}
    counts = {"timeout": 0, "unscored": 0, "scored": 0}
    for r, key in zip(rows, ORDER, strict=True):
        need(r["key"] == key, "order")
        item = {k: v for k, v in r.items() if k != "states"}
        item["key"] = "scratch-" + key
        evidence.row(item, {"hints": errors})
        counts[r["status"]] += 1
        tested[key] = r["reward"]
        states = r["states"]
        need(all(word in errors for word in r.get("hints", [])), "hint")
        if key in ORDER[:2] or r["status"] != "scored":
            need(states is None, "outside")
        elif r["status"] == "scored":
            need(
                type(states) is dict
                and states.keys() == reduce.TOPICS.keys()
                and all(s in ("pass", "fail", "unknown") for s in states.values()),
                "states",
            )
            observed[key] = states
    calibrated = tested["noop"] == 0 and tested["reference"] == 1
    comparable = calibrated and tested["original"] == tested["modified"] == 0.29
    known = {k: sum(x != "unknown" for x in v.values()) for k, v in observed.items()}
    pairs = (
        []
        if not comparable
        else [k for k in reduce.TOPICS if all(s[k] != "unknown" for s in observed.values())]
    )
    return dict(
        calibrated=calibrated,
        replicated=comparable,
        scores=tested,
        counts=counts,
        explicit=known,
        states=observed,
        paired=pairs,
        changed=[k for k in pairs if observed["original"][k] != observed["modified"][k]],
    )


def evaluate(folder, raw):
    try:
        lock(folder)
        return assess(raw, core._read_record(folder.parent / "v73/protocol.json")["hints"])
    except (TypeError, KeyError, AttributeError, IndexError) as exc:
        raise ValueError("report") from exc


def batch(root, folder):
    raw = core._read_record(root / "batch.json")
    value = evaluate(folder, raw)
    need(
        (root / "start.json").read_bytes()
        == canonical({k: v for k, v in raw.items() if k != "runs"}),
        "start",
    )
    for row in raw["runs"]:
        need((root / (row["key"] + ".json")).read_bytes() == canonical(row), "entry")
    return dict(batch=raw, summary=value)


def read(folder):
    record = core._read_record(folder / "result.json")
    need(contract.pin(record) == RESULT, "archive")
    need(
        contract.pin(evaluate(folder, record["batch"])) == contract.pin(record["summary"]),
        "summary",
    )
    return record
