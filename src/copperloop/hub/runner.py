"""Check both runs of the DW-HUB controller development matrix."""

import base64
import json
import zlib
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import exercise, vectors

LOCK = "969166aa4683ca6702d5019341afc489e82c3fe0147bc5330620c815ad65b211"


def unpack(row, field, size):
    decoder = zlib.decompressobj()
    raw = decoder.decompress(base64.b64decode(row[field], validate=True), size + 1)
    need(decoder.eof and not decoder.unused_data and len(raw) == size, "trace framing")
    return raw


def audit(batch, earlier=False):
    report = batch["report"]
    scripts = dict(vectors.scenarios())
    if not earlier:
        need(report["files"] == exercise.sources(), "controller drift")
    expected = {"original", *exercise.MUTATIONS}
    if earlier:
        expected.remove("residual")
    need(set(report["results"]) == expected, "missing mutation")
    matrix = {}
    for mode, rows in report["results"].items():
        need(set(rows) == scripts.keys(), "scenario coverage")
        matrix[mode] = []
        for name, script in scripts.items():
            data = rows[name]
            size = len(script.steps) * 48
            raw = unpack(data, "wire", size)
            checked = exercise.assess(script, raw)
            need(all(data[k] == v for k, v in checked.items() if k != "wire"), "trace assessment")
            if mode == "original":
                arm = unpack(data, "arm_wire", size)
                need(
                    raw == arm and data["arm_sha256"] == digest(arm) and data["differences"] == 0,
                    "ABI drift",
                )
            if checked["failed"]:
                matrix[mode].append(name)
    return matrix


def load(folder):
    records = core._read_record(folder / "records.json")
    need(
        pin(records) == LOCK and digest((folder / "PLAN.md").read_bytes()) == records["plan"],
        "controller lock",
    )
    for name in ("earlier", "current"):
        row = records[name]
        need(row["replays"] == [pin(row["batch"])] * 2, "paired runs")
    return records


def summary(records):
    before = records["earlier"]["batch"]
    after = records["current"]["batch"]
    need(before["input"] == after["input"] and len(after["input"]) == 24, "changed inputs")
    defects = audit(before, True)
    outcome = audit(after)
    need(defects["original"] == outcome["residual"] == ["scanner-rearm"], "witness")
    need(not outcome["original"] and all(outcome[k] for k in exercise.MUTATIONS), "control")
    results = after["report"]["results"]
    need(
        all(
            row["output"] == results["residual"][key]["output"]
            for key, row in before["report"]["results"]["original"].items()
        ),
        "reproduce prior fault",
    )
    return dict(
        task=after["task"],
        scenarios=len(results["original"]),
        frames=sum(row["frames"] for row in results["original"].values()),
        arm_text_bytes=after["report"]["text_bytes"],
        architectures=["armv6-m", "x86_64"],
        mutations=len(exercise.MUTATIONS),
        caught={k: len(outcome[k]) for k in exercise.MUTATIONS},
        prior=defects["original"],
        failures=outcome["original"],
        external_grading=False,
    )


def inspect(records, period, mode, name):
    row = records[period]["batch"]["report"]["results"].get(mode, {}).get(name)
    need(row is not None, "unknown recording")
    script = dict(vectors.scenarios())[name]
    raw = unpack(row, "wire", len(script.steps) * 48)
    result = []
    for i, (frame, want) in enumerate(script.steps):
        data = raw[48 * i : 48 * i + 48]
        result.append(
            dict(
                frame=i,
                time_us=int.from_bytes(frame[:4], "little"),
                expected=want,
                observed=vectors.observations(data),
                faults=vectors.violations(frame, want, data),
            )
        )
    return result


def arguments(cmd):
    sub = cmd.add_parser("hub", help="Inspect offline DW-HUB-200 controller traces").add_subparsers(
        dest="action", required=True
    )
    for action in ("check", "inspect", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "inspect":
            p.add_argument("scenario", choices=list(dict(vectors.scenarios())))
            p.add_argument("--period", choices=["earlier", "current"], default="current")
            p.add_argument("--mode", choices=["original", *exercise.MUTATIONS], default="original")
        elif action == "compare":
            p.add_argument("observed", type=Path)


def main(args):
    records = load(args.archive)
    if args.action == "inspect":
        value = inspect(records, args.period, args.mode, args.scenario)
    elif args.action == "compare":
        value = dict(
            identical=pin(core._read_record(args.observed)) == records["current"]["replays"][0]
        )
    else:
        value = summary(records)
    print(json.dumps(value, allow_nan=False, sort_keys=True))
    return 2 if args.action == "compare" and not value["identical"] else 0
