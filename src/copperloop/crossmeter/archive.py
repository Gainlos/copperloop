"""Audit the complete observation ledger separately from the sampled MCP transport."""

import gzip
from pathlib import Path

from ..blind.workorder import digest, parse
from ..blindprobe import audit as origin
from ..blindprobe import transfer
from ..docking.contract import pin
from ..leverboard import runner as board
from ..revision import core
from ..transferlab.contract import need
from . import analysis, receipts, study

POLICY = "03e0bfab10b5d8230708709a48df8fa6cb2f5b207a63a4c7e6301dfcdefffb03"
LOCK = "fa27aaf29112817ee9f27abc03b9035b6510eabff18a9e61a8907242e469dfcb"


def spec(folder):
    policy = core._read_record(folder / "protocol.json")
    earlier = origin.protocol(folder.parent / "v87")
    need(
        pin(policy) == POLICY
        and policy["source"] == board.LOCK
        and policy["base"] == origin.POLICY,
        "policy",
    )
    need(
        policy["adapter"] == digest(Path(study.__file__).read_bytes())
        and policy["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "inputs",
    )
    need(
        policy["client"] == earlier["client"] == transfer.identity()
        and policy["image"] == earlier["image"],
        "transfer",
    )
    need(
        study.sample() == policy["orders"]
        and policy["jobs"] == pin(study.population())
        and policy["sensors"] == pin([study.measurement(x) for x in study.LEVELS]),
        "sampling",
    )
    return policy


def evaluate(folder, record):
    policy = spec(folder)
    jobs = analysis.ground()
    need(pin(jobs) == policy["jobs"], "jobs")
    data, scores = analysis.evaluate(record["grid"], jobs)
    data["mcp"] = analysis.compare(policy, record["batches"], record["grid"])
    receipts.verify(record["native"])
    data["engineering"] = dict(versions=len(record["native"]), checks=2 * len(record["native"]))
    return data, scores


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["code"]
        == {
            Path(m.__file__).name: digest(Path(m.__file__).read_bytes())
            for m in (analysis, receipts)
        },
        "study",
    )
    path = folder / "records.json.gz"
    need(not path.is_symlink() and path.stat().st_size <= 2_000_000, "payload")
    raw = path.read_bytes()
    need(digest(raw) == meta["payload"], "digest")
    record = parse(gzip.decompress(raw))
    summary, scores = evaluate(folder, record)
    need(pin(summary) == pin(meta["summary"]) and pin(scores) == meta["scores"], "analysis")
    return summary, scores, record
