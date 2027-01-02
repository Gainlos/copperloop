"""Isolated part selection, CAD export and fixed comparison on the public dock."""

import csv
import io
import json
import tempfile
import zipfile
from pathlib import Path

from ci import pcba_dock as dock
from ci import pcba_dock_paths as paths
from ci import pcba_public as source
from ci import pcba_public_controls as public
from copperloop.dockeco import choose
from copperloop.docking import archive, candidate, contract, delivery
from copperloop.revision import core

FOLDER = paths.ROOT / "v74"
SRC = Path(choose.__file__).parent
SELECT = (
    dock.BASE
    + """
python3 -IB delivery.py check
python3 -IB choose.py select
"""
)
WRAPPER = b"""from choose import apply,run
apply(run())
"""


def payload(brief, visible):
    files = {
        ("seed.py" if k == "design.py" else k): ((dock.SRC / k).read_bytes(), 0o644)
        for k in delivery.CODE
    }
    files.update(
        {
            "design.py": (WRAPPER, 0o644),
            "choose.py": ((SRC / "choose.py").read_bytes(), 0o644),
            "visible.json": (json.dumps(visible, sort_keys=True).encode(), 0o644),
            "instruction.md": (brief, 0o644),
        }
    )
    return public.bundle(files)


def reference_materials(row, visible):
    # Independent host check of the participant-visible catalogue only.
    with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
        raw = z.read(dock.TASK + "/environment/given/parts/capacitors.csv")
    key = source.digest(raw)
    source.require(key == visible["/app/given/parts/capacitors.csv"], "catalogue")
    table = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    return choose.select(table) | dict(source=key)


def build(folder):
    policy, prior = archive.load(paths.ROOT / "v72")
    row, build, visible, brief = dock.context()
    source.require(
        contract.pin(dock.spec(paths.ROOT / "v72", policy["receipt"], policy["checks"]))
        == archive.POLICY,
        "base",
    )
    pilot = row["contract"]
    core._fresh(folder, (FOLDER, dock.SRC, source.CACHE))
    with tempfile.TemporaryDirectory() as tmp:
        docker = public.Docker(Path(tmp))
        dock.load(docker, pilot, build)
        request = payload(brief, visible)
        selection = json.loads(dock.limited(docker, pilot, dock.IMAGE, SELECT, request))
        source.require(
            contract.pin(selection) == contract.pin(reference_materials(row, visible)), "decision"
        )
        folder.mkdir(parents=True)
        core._write_record(folder / "selection.json", selection)
        source.require(selection["action"] == "change", "no_change")
        raw = dock.limited(docker, pilot, dock.IMAGE, dock.PRODUCE, request)
        packed, receipt = candidate.receive(raw, expected=delivery.NAMES)
        binding = receipt["binding_sha256"]
        data = dock.materialize(packed, binding)
        core._write_snapshot(folder / "dock", data)
        checks = dock.checks(docker, pilot, packed, binding)
        facts = dict(
            selection=selection, receipt=receipt, checks=checks, guest=source.digest(request)
        )
        core._write_record(folder / "build.json", facts)
        source.require(checks == policy["checks"], "native differences")
        return facts


ORDERS = [
    ["noop", "reference", "original", "modified"],
    ["noop", "reference", "modified", "original"],
]


def protocol(facts, spice):
    from copperloop.dockdiag import evidence

    return dict(
        schema="dock-eco-1",
        task=dock.TASK,
        plan=source.digest((FOLDER / "PLAN.md").read_bytes()),
        prior=archive.RESULT,
        diagnostic=evidence.RESULT,
        driver=source.digest(Path(__file__).read_bytes()),
        modules={
            s: source.digest((SRC / (s + ".py")).read_bytes())
            for s in ("changecheck", "storage", "choose")
        },
        treatment="scratch",
        orders=ORDERS,
        build=facts,
        spice=spice,
        repetitions=[dict(build=contract.pin(facts), spice=contract.pin(spice))] * 2,
    )


def changed_project(root, receipt):
    names = set(delivery.NAMES)
    source.require(
        root.is_dir() and not root.is_symlink() and names == {f.name for f in root.iterdir()},
        "project",
    )
    content = {}
    for f in receipt["files"]:
        file = root / f["name"]
        source.require(
            file.is_file()
            and not file.is_symlink()
            and file.stat().st_nlink == 1
            and file.stat().st_size == f["size"],
            "file",
        )
        content[file.name] = file.read_bytes()
    packed, actual = candidate._canonical(content)
    source.require(contract.pin(actual) == contract.pin(receipt), "stale material")
    return content, dock.files(packed, receipt["binding_sha256"])


def simulation(folder):
    from ci import dock_step as sim
    from copperloop.dockeco import storage

    facts = core._read_record(folder / "build.json")
    changed_project(folder / "dock", facts["receipt"])
    uf = facts["selection"]["metrics"]["nominal_pf"] / 1e6
    measured, decks = {}, {}
    with tempfile.TemporaryDirectory() as t:
        d = public.Docker(Path(t))
        source.require(d.image(dock.ORIGIN)["Id"] == dock.ORIGIN, "worker")
        for k in storage.transient.STEPS_NS:
            deck = storage.deck(k, uf)
            decks[str(k)] = source.digest(deck)
            measured[str(k)] = sim.parse(dock.limited(d, sim.PILOT, dock.ORIGIN, sim.SCRIPT, deck))
    result = dict(measured=measured, decks=decks)
    summary = storage.report(facts["selection"], result)
    core._write_record(folder / "spice.json", result)
    return summary


def execute(original, modified, sink, n):
    from copperloop.dockeco.archive import POLICY

    from copperloop.dockdiag import evidence
    from copperloop.dockeco import changecheck, storage

    policy, prior = archive.load(paths.ROOT / "v72")
    evidence.load(paths.FOLDER)
    source.require(contract.pin(paths.protocol()) == evidence.POLICY, "path driver")
    config = core._read_record(FOLDER / "protocol.json")
    facts = config["build"]
    source.require(
        contract.pin(config) == POLICY == contract.pin(protocol(facts, config["spice"])), "eco lock"
    )
    source.require(
        contract.pin(dock.spec(paths.ROOT / "v72", policy["receipt"], policy["checks"]))
        == archive.POLICY,
        "upstream",
    )
    storage.report(facts["selection"], config["spice"])
    row, base, visible, brief = dock.context()
    source.require(
        contract.pin(reference_materials(row, visible)) == contract.pin(facts["selection"]), "parts"
    )
    source.require(facts["guest"] == source.digest(payload(brief, visible)), "producer")
    before, initial = changed_project(original, policy["receipt"])
    after, final = changed_project(modified, facts["receipt"])
    inspection = changecheck.verify(before, after, facts["selection"]["replacement"])
    source.require(inspection["copper_sha256"] == prior["readback"]["copper_sha256"], "revision")
    pilot = row["contract"]
    core._fresh(sink, (paths.ROOT, source.CACHE, original, modified, dock.SRC))
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        dock.load(docker, pilot, base)
        tools = docker.run(dock.IMAGE, pilot, "probe").decode().splitlines()
        source.require(tools == archive.TOOLS, "runtime")
        header = dict(policy=POLICY, batch=n, tools=tools, inspection=inspection)
        sink.mkdir(parents=True)
        core._write_record(sink / "start.json", header)
        inputs, failure = paths.triplet(docker, pilot, row, initial)
        inputs["original"] = inputs.pop("independent")
        with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
            tests = public.stage(z, dock.TASK, "tests")
            source.require(not (tests.keys() & final.keys()), "overlap")
            inputs["modified"] = public.bundle({**tests, **final})
        rows = []
        for key in ORDERS[n - 1]:
            result = dict(key=key, **paths.task(docker, pilot, "scratch", key, inputs, failure))
            rows.append(result)
            core._write_record(sink / (key + ".json"), result)
            print(json.dumps(result), flush=True)
        core._write_record(sink / "batch.json", dict(**header, runs=rows))
        return 0 if all(x["status"] == "scored" for x in rows) else 2


def main():
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", type=Path, required=True)
    t = sub.add_parser("trial")
    t.add_argument("--out", type=Path, required=True)
    t.add_argument("--batch", type=int, choices=(1, 2), required=True)
    t.add_argument("original", type=Path)
    t.add_argument("modified", type=Path)
    a = p.parse_args()
    source.require(".." not in a.out.parts, "path")
    if a.action == "trial":
        return execute(a.original, a.modified, a.out, a.batch)
    facts = build(a.out)
    print(json.dumps(dict(facts=facts, physical=simulation(a.out))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
