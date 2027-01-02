from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import pytest

from copperloop.cli import main
from copperloop.receivers.spec import BOARDS
from copperloop.suite import audit, policies

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/evaluation/v21/controls"
PARTICIPANT = ROOT / "participants/receiver.py"


@pytest.fixture(scope="module")
def program():
    assert sha256(PARTICIPANT.read_bytes()).hexdigest() == policies.PROGRAM
    return run_path(str(PARTICIPANT))


def test_parser_uses_port_and_net_names(program):
    text = """(kicad_pcb
    (footprint "package" (property "Reference" "U7") (property "Value" "MCU")
       (pad "3" (net 33 "V(EN)")))
    (footprint "package" (property "Reference" "R81") (property "Value" "4.7k")
       (pad "2" (net "VIN")) (pad "1" (net "V(EN)")))
    (footprint "package" (property "Reference" "R10") (property "Value" "22k")
       (pad "1" (net "GND")) (pad "2" (net 33 "V(EN)"))))"""
    brief = dict(
        ports=[dict(signal="vout", reference="U7", pin="3", driven_net="VIN")],
        stock_si=dict(series_R={}, shunt_R={}),
    )
    ports = program["recover"](text, brief)
    assert ports[0]["bindings"] == dict(series_R=["R81", "4.7k"], shunt_R=["R10", "22k"])
    with pytest.raises(ValueError, match="Incomplete"):
        program["recover"](text.replace('"VIN"', '"VIN2"'), brief)


def test_ramp_and_transient(program):
    f = program["ramp"]
    assert f(-1, 200) == f(0, 200) == 0
    assert 0 < f(0.5, 200) < f(1, 200) < f(5, 200)
    assert f(1000000, 200) == 1
    source = dict(load_ohm=1e6, dc=0, level=5, width_us=200, sink_a=0)
    v, drive = program["voltage"](source, 1000, 1000, 1e-6, 200)
    assert drive == 5
    after, drive = program["voltage"](source, 1000, 1000, 1e-6, 300)
    assert drive == 0 and 0 < after < v


def test_unchanged_script_reproduces_search_from_observed_bindings(program):
    evidence = audit.read(DATA / "evidence.json")
    for row in evidence["trials"]:
        task = BOARDS[row["name"].split("-")[-1].upper()]
        trace = row["trace"]
        _, actual = program["solve"](task.public(), trace["ports"], row["policy"])
        for key, value in actual.items():
            if key == "margin":
                assert trace[key] == pytest.approx(value, abs=1e-12)
            else:
                assert trace[key] == value


def test_transport_recovery_limits():
    assert main(["suite", "check-policies", str(DATA)]) == 0
    result = policies.check(DATA)
    assert result["prior"]["runtime_errors"] == 1
    assert result["primary"]["observed"] == 12 and result["primary"]["runtime_errors"] == 0
    assert result["primary"]["probes"] == 3 * (2 * 54 + 2 * 520)
    assert result["by_policy"]["nominal"]["passed"] == 3
    assert result["by_policy"]["center"]["passed"] == 3
    assert result["by_policy"]["envelope"]["passed"] == 4
    assert result["distinct_submissions"] < 12
    assert all(r["nominal_passed"] for r in result["trials"])
    assert not any(r["disagreements"] for r in result["trials"])


@pytest.mark.parametrize(
    "change", ["input", "submitted", "prior", "program", "measurement", "plan"]
)
def test_require_paired_evidence(change):
    data = audit.read(DATA / "evidence.json")
    row = data["trials"][0]
    if change == "input":
        row["trace"]["requirements_sha256"] = "0" * 64
    elif change == "submitted":
        row["trace"]["submission_sha256"] = "f" * 64
    elif change == "prior":
        data["prior"][0]["trace"]["eligible"] = 1
    elif change == "program":
        row["program_sha256"] = "0" * 64
    elif change == "measurement":
        row["values"][0] = 0
    else:
        data["trials"].append(deepcopy(row))
    with pytest.raises(ValueError):
        policies.summarize(data)
