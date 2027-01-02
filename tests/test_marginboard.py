from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.marginboard import runner as r

ROOT = Path("docs/evaluation/v115")


@pytest.fixture(scope="module")
def study():
    return r.load(ROOT)


def test_change_set(study):
    values = study["verified"]
    assert values["gain_mv"] == 1.364262
    assert values["mm"] == 236.822 and values["vias"] == 11
    assert values["changed"] == ["Sense.kicad_sym", "board.kicad_pcb", "board.kicad_sch", "bom.csv"]
    for d in values["results"].values():
        assert [x["warnings"] for x in d["native"]] == [0, 13]


@pytest.mark.parametrize(
    "field",
    ["margin", "version", "links", "pinout", "files", "changed", "parts", "layout", "missing"],
)
def test_reject(field, study):
    data = deepcopy(study["receipts"])
    row = data["L177"]
    check = row["check"]
    if field == "margin":
        check["margins"][2] += 1
    if field == "version":
        row["reports"][0]["version"] = "10.0.8"
    if field == "links":
        row["reports"][1]["opens"] = 1
    if field == "pinout":
        check["pinout"] = None
    if field == "files":
        check["files"]["Sense.kicad_sym"] = data["L250"]["check"]["files"]["Sense.kicad_sym"]
    if field == "changed":
        check["changed"] = ["V5"]
    if field == "parts":
        check["design"] = data["L250"]["check"]["design"]
    if field == "layout":
        check["vias"] += 1
    if field == "missing":
        del data["L250"]
    with pytest.raises(ValueError):
        r.e.verify(ROOT, data)
