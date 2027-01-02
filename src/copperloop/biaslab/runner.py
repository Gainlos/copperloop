"""Authenticated trace replay with an optional inspection of any of the 108 cases."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..hubeco import runner as earlier
from ..revision import core
from ..transferlab.contract import need
from . import cases, readout

LOCK = "e068989ea17b6989d074cfdae43adde745ad58497b8c3557a08b57c3ce96e4aa"


def load(folder):
    record = core._read_record(folder / "study.json")
    need(
        pin(record) == LOCK and record["plan"] == digest((folder / "PLAN.md").read_bytes()), "study"
    )
    for file, sha in record["code"].items():
        need(digest(Path(__file__).with_name(file).read_bytes()) == sha, "implementation")
    doc = earlier.load(folder.parent / "v81")
    need(
        record["binding"] == earlier.LOCK
        and doc["measured"]["summary"]["files"]["board.kicad_pcb"] == record["inputs"]["project"]
        and doc["measured"]["summary"]["pinout"] == record["inputs"]["pinout"],
        "lineage",
    )
    sample = folder / "probes.json.gz"
    need(not sample.is_symlink() and sample.stat().st_size < 1000000, "capture size")
    compressed = sample.read_bytes()
    need(digest(compressed) == record["compressed"], "payload")
    raw = gzip.decompress(compressed)
    need(record["replays"] == [digest(raw)] * 2, "repeated")
    payload = parse(raw)
    need(payload["network"] == record["inputs"], "extraction")
    return record, payload


def verify(folder):
    record, doc = load(folder)
    stats = readout.summary(doc)
    need(pin(record["summary"]) == pin(stats), "readout")
    return stats


def inspect(doc, index, step):
    need(0 <= index < len(cases.cases()) and step in cases.STEPS, "trace selector")
    row = doc["results"]["grid"][str(step)][index // 9]["batch"][index % 9]
    configuration = cases.cases()[index]
    return dict(
        id=index,
        case=configuration,
        outcome=readout.classify(row, configuration["mode"]),
        step_us=step,
        columns=["time_us", "out_uv", "sense_uv", "lower_uv", "upper_uv"],
        samples=[[t, *v] for t, v in zip(cases.TICKS, row, strict=True)],
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "biaslab", help="Replay time-domain accessory sensing measurements"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "matrix", "controls", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "inspect":
            p.add_argument("case", type=int)
            p.add_argument("--step-us", choices=cases.STEPS, type=int, default=5)
        if action == "compare":
            p.add_argument("observed", type=Path)


def main(args):
    record, doc = load(args.archive)
    if args.action == "compare":
        path = args.observed
        need(not path.is_symlink() and path.is_file() and path.stat().st_size <= 2**20, "capture")
        with gzip.open(path, "rb") as stream:
            source = stream.read(16 * 1024**2)
        need(
            len(source) < 16 * 1024**2 and digest(source) == record["replays"][0],
            "different result",
        )
        value = dict(reproduced=True)
    elif args.action == "inspect":
        value = inspect(doc, args.case, args.step_us)
    elif args.action == "controls":
        value = readout.controls(doc)
    elif args.action == "matrix":
        value = readout.grid(doc)[-1]
    else:
        value = readout.summary(doc)
        need(pin(value) == pin(record["summary"]), "replay")
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
