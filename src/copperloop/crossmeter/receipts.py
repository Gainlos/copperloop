"""Validate all acceptable targets, regardless of which the search selected."""

from ..docking.contract import pin
from ..leverboard import readback
from ..leverboard import runner as board
from ..leverlab import fixture as f
from ..leverlab import runner as lab
from ..revision import core
from ..transferlab.contract import need
from . import study


def feasible():
    return [study.design(x) for x in study.LEVELS if min(study.measurement(x)) >= 0]


def inspect(parent, directories):
    previous = board.load(parent / "v89")
    need(len(directories) == 3, "three shards")
    master = previous["measured"]["routing"]
    sample = previous["measured"]["deliveries"][pin(f.PROBES[2])]
    # Verify a previously measured identity to bind every variant to one physical layout.
    root = next(
        path / pin(f.PROBES[2]) / "project"
        for path in directories
        if (path / pin(f.PROBES[2])).is_dir()
    )
    original = core._read_snapshot(root, sample["checked"]["files"])
    all_rows = {}
    for i, path in enumerate(directories):
        designs = feasible()[i::3]
        packet = readback.capture(path, previous["stock"], designs)
        need(pin(packet["routing"]) == pin(master), "different board")
        for key, row in packet["deliveries"].items():
            checked = row["checked"]
            files = core._read_snapshot(path / key / "project", checked["files"])
            need(
                pin(readback.inspect(files, previous["stock"], original)) == pin(checked),
                "engineering change",
            )
            all_rows[key] = row
    return all_rows


def verify(records):
    need(set(records) == {pin(d) for d in feasible()} and len(records) == 27, "targets")
    digests = set()
    for design in feasible():
        entry = records[pin(design)]
        readback.native(entry["reports"])
        row = entry["checked"]
        need(
            pin(row["selection"]) == pin(lab.inspect(design))
            and row["pinout"] == readback.INDEX
            and not row["selection"]["failures"],
            "qualification",
        )
        digests.add(pin(row["files"]))
    need(len(digests) == 27, "duplicates")


def export(doc, records, point, master, out):
    from ..leverboard import build

    files = board.saved(doc, master, 2)
    choice = study.design(study.LEVELS[point])
    data = build.project(files["board.kicad_pcb"], doc["stock"], choice)
    receipt = records[pin(choice)]["checked"]
    need(core._index(data) == receipt["files"], "not measured")
    core._write_snapshot(out, data)
    saved = core._read_snapshot(out, receipt["files"])
    need(pin(readback.inspect(saved, doc["stock"], files)) == pin(receipt), "project")
    return receipt
