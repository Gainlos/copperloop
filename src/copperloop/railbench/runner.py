"""Review fixed switching windows, repeat the local kernel, or check native receipts."""

import gzip
import json
import tempfile
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..lightlab import runner as light
from ..revision import core
from ..surgelab import runner as surge
from ..transferlab.contract import need
from . import circuit, engine, judge, replay

LOCK = "a22c264aa4c3760520019752a6e6855d77293ecf907306b31e4c719b134b9018"


def code():
    return {
        m.__name__: digest(Path(m.__file__).read_bytes()) for m in (engine, circuit, judge, replay)
    }


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["code"] == code()
        and meta["plan"] == digest((folder / "PLAN.md").read_bytes())
        and engine.SOURCE == meta["kernel"] == digest(engine.KERNEL.read_bytes()),
        "study",
    )
    need(meta["parents"] == [surge.LOCK, light.LOCK], "parents")
    need(pin(core._read_record(folder / "catalog.json")) == meta["stock"], "inventory")
    path = folder / "windows.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 6000000, "size")
    buf = path.read_bytes()
    need(
        digest(buf) == meta["payload"] and meta["replays"] == [pin(meta["reports"])] * 2,
        "replication",
    )
    judge.replay_gate(meta["reports"])
    return meta, buf


def negative(binary):
    return judge.assess(engine.simulate(binary, (51000, 2200, "nominal", 45, 8), 10, 2))


def verify(folder, repeat=False, native=None):
    meta, buf = load(folder)
    src = surge.load(folder.parent / "v95")[0]
    need(src["result"]["selected"] == "bias10", "input")
    _, values = light.load(folder.parent / "v92")
    need(
        not values["joint"]["endpoints"]["failures"]
        and abs(values["joint"]["nominal"]["readings"][0]["current"][0] - 49.5340564) < 1e-6,
        "lamp",
    )
    data = parse(gzip.decompress(buf))
    need(meta["batches"] == [pin(data)] * 2, "repeated windows")
    result = judge.report(data)
    need(
        pin(result) == pin(meta["result"])
        and pin(circuit.graph(*result["selected"])) == pin(meta["graph"]),
        "result",
    )
    if repeat or native:
        with tempfile.TemporaryDirectory() as tmp:
            binary = engine.compile_local(Path(tmp))
            if repeat:
                actual = engine.run(binary)
                need(
                    pin(actual) == pin(data) and pin(negative(binary)) == pin(meta["negative"]),
                    "kernel drift",
                )
            if native:
                for i, row in enumerate(meta["reports"]):
                    trace = engine.simulate(binary, row["case"], 10, 1)
                    need(
                        pin(trace) == row["trace"]
                        and digest(replay.deck(trace, row["mutation"])) == row["net"],
                        "drive",
                    )
                    path = native / f"{i}.gz"
                    need(not path.is_symlink() and path.stat().st_size < 5000000, "record")
                    raw = gzip.decompress(path.read_bytes())
                    need(digest(raw) == row["observed"], "raw")
                    need({**row, **replay.compare(trace, raw)} == row, "residual")
    return result


def arguments(cmd):
    sub = cmd.add_parser(
        "railbench", help="Compare switched rail responses under lamp transitions"
    ).add_subparsers(dest="action", required=True)
    for action in ("summary", "check", "repeat", "inspect", "raw"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("id", type=int)
        if action == "raw":
            p.add_argument("batch", type=Path)


def main(a):
    if a.action in ("check", "repeat", "raw"):
        value = verify(a.folder, a.action == "repeat", getattr(a, "batch", None))
    else:
        meta, buf = load(a.folder)
        value = meta["result"]
        if a.action == "inspect":
            data = parse(gzip.decompress(buf))
            need(0 <= a.id < len(data), "case")
            value = dict(**data[a.id], result=judge.assess(data[a.id]))
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
