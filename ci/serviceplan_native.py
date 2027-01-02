"""Validate every handoff, rerun KiCad once per unique content digest."""

import argparse
import tempfile
from pathlib import Path

from ci import pcba_hub as hub
from ci import pcba_hub_eco as tools
from copperloop.docking.contract import pin
from copperloop.revision import core
from copperloop.servicebench import runner
from copperloop.serviceplan import judge, study
from copperloop.transferlab.contract import need


def read(folder, policy):
    trial = core._read_record(folder / "trial.json")
    need(trial["protocol"] == policy, "protocol")
    for key, session in trial["sessions"].items():
        need(pin(session) == pin(core._read_record(folder / (key + ".json"))), "session drift")
        if "issue" in session or "review" in session["decision"]:
            need(not (folder / key).exists() and "handoff" not in session, "unexpected files")
            continue
        files = core._read_snapshot(folder / key, session["handoff"])
        yield pin(session["handoff"]), session["decision"], files


def execute(project, first, second, out):
    root = Path(__file__).resolve().parents[1]
    archive = root / "docs" / "evaluation"
    _, prior = runner.load(archive / "v85")
    original = core._read_snapshot(project, prior["summary"]["files"])
    spec = core._read_record(archive / "v86" / "protocol.json")
    need(pin(study.protocol(archive / "v86", spec["guest"])) == pin(spec), "protocol")
    core._fresh(out, (project, first, second, archive, root / "src", root / "ci"))
    out.mkdir(parents=True)
    row, _ = hub.context()
    known = {}
    with tempfile.TemporaryDirectory() as temp:
        docker = tools.public.Docker(Path(temp))
        for folder in (first, second):
            for index, decision, files in read(folder, pin(spec)):
                if index in known:
                    need(known[index] == decision, "identity")
                    continue
                judge.project(files, original, decision)
                reports = tools.native(docker, row["contract"], files)
                record = dict(decision=decision, index=core._index(files), native=reports)
                core._write_record(out / (index + ".json"), record)
                print(decision, pin(reports) == pin(prior["submitted"]), flush=True)
                known[index] = decision


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("project", "first", "second", "out"):
        p.add_argument(name, type=Path)
    execute(**vars(p.parse_args()))
