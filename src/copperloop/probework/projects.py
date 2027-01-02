"""Construct and independently read back local variants of the frozen projects."""

from ..docking.contract import pin
from ..leverboard import build, readback
from ..leverboard import runner as lever
from ..revision import core
from ..servicebench import evidence, policy, revision
from ..servicebench import runner as hub
from ..stresstest import study
from ..transferlab.contract import need

KEYS = (
    "L049",
    "L177",
    "L242",
    "L168",
    "L176",
    "L382",
    "B01.000",
    "B05.000",
    "B01.004",
    "B01.407",
    "B03.022",
    "B04.153",
)
CASES = {case[1]: case for case in study.population() if case[1] in KEYS}


def sources(base, levers, dock):
    study_l = lever.load(base / "v89")
    initial = lever.saved(study_l, levers, 2)
    _, prior = hub.load(base / "v85")
    files = core._read_snapshot(dock, prior["summary"]["files"])
    return study_l["stock"], initial, files


def generate(source, case):
    stock, base, files = source
    if case[0] == "lever":
        return build.project(base["board.kicad_pcb"], stock, case[2])
    return revision.replace(files, policy.changes(case[2]))


def read(source, saved, key):
    stock, base, files = source
    family, _, expected = CASES[key]
    if family == "lever":
        design = tuple(readback.inspect(saved, stock, base)["selection"]["design"])
    else:
        design = policy.apply(evidence.examine(saved, files))
    actual = (family, key, design)
    need(design == expected and saved == generate(source, actual), "wrong project")
    return actual


def verify_native(base, case, reports):
    if case[0] == "lever":
        readback.native(reports)
    else:
        _, prior = hub.load(base / "v85")
        need(pin(prior["submitted"]) == pin(reports), "dock delta")
