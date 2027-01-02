from copy import deepcopy
from pathlib import Path

import pytest
from sexpdata import loads

from copperloop.blind.workorder import parse
from copperloop.board import child, children
from copperloop.transferlab import (
    archive,
    audit,
    board,
    complete,
    contract,
    replay,
    validation,
    witness,
)

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation"
F = ROOT / "v46"


@pytest.fixture(scope="module")
def data():
    return parse((F / "measurements.json").read_bytes())


def test_prior_incident_is_preserved_and_new_qualification_is_bound():
    old = audit.load(ROOT / "v45")
    assert old["totals"]["statuses"] == {"unresolved": 19, "invalid_delivery": 8}
    assert not old["totals"]["calibrated"]
    interim = validation.load(F)
    assert not interim["totals"]["calibrated"] and interim["totals"]["validated_controls"] == 21
    actual = archive.load(ROOT / "v47")
    t = actual["totals"]
    assert t["calibrated"] and t["equivalent"] and t["participant_pass"] == 4
    assert t["validated_controls"] == t["controls"] == 23
    assert t["statuses"] == {
        "pass": 8,
        "invalid_delivery": 8,
        "electrical_failure": 5,
        "physical_failure": 5,
        "unresolved": 1,
    }
    assert actual["cases"]["PWR10-cc/plane"]["compromised"] == ["/VBUS"]
    assert actual["cases"]["CTL01-cc/outage"]["errors"] == {"engine": "ngspice_missing"}


def test_fixed_metadata_only_changes_generated_instances(data):
    job = "CTL01-cc"
    channels = data["participants"][job]["channels"]
    raw = b'(kicad_pcb (version 20260206) (property "Datasheet" "keep"))\n'
    generated = board.add(raw, contract.JOBS[job], channels)
    filled = complete.metadata(generated, job, channels)
    assert filled.startswith(raw[:-2]) and filled.endswith(b")\n")
    assert complete.metadata(generated, job, channels) == filled
    devices = list(children(loads(filled.decode()), "footprint"))
    assert len(devices) == 6
    ids = set()
    for module in devices:
        props = {p[1]: p for p in children(module, "property")}
        assert set(props) == {"Reference", "Value", "Description", "Datasheet"}
        for label in ["Description", "Datasheet"]:
            prop = props[label]
            assert prop[2] == ""
            key = child(prop, "uuid")[1]
            assert key == contract.uid("footprint", props["Reference"][2], label)
            assert key not in ids
            ids.add(key)
    with pytest.raises(ValueError, match="instance_scope"):
        complete.metadata(filled, job, channels)


def test_all_four_open_witnesses_are_explicit_and_only_for_one_failure(data):
    choices = witness.allowed(F)
    observed = set()
    for old in ("measurements.json", "repeat.json"):
        trial = parse((ROOT / "v45" / old).read_bytes())
        observed.add(trial["cases"][witness.KEY]["physical"]["after"]["diagnostics"])
    assert len(observed) == 2 and observed < choices.keys()
    for key, pair in choices.items():
        trial = deepcopy(data)
        trial["cases"][witness.KEY]["physical"]["after"]["diagnostics"] = key
        receipt = validation.reconcile(trial, choices)
        assert receipt == dict(digest=key, ordered_endpoints=pair)
    trial = deepcopy(data)
    trial["cases"][witness.KEY]["physical"]["after"]["diagnostics"] = "0" * 64
    with pytest.raises(ValueError, match="unrecognized_open_evidence"):
        validation.reconcile(trial, choices)


def test_saved_byte_drift_still_fails_even_in_the_authorized_open_control(data):
    trial = deepcopy(data)
    trial["cases"][witness.KEY]["physical"]["after"]["saved"] = "0" * 64
    result = validation.compare(F, data, trial)
    assert not result["totals"]["calibrated"]
    assert result["cases"][witness.KEY]["issue"] == "disputed_record"


@pytest.mark.parametrize(
    ("where", "error"),
    [
        ("bill", "controlled_design"),
        ("copper", "plane_area"),
        ("native", "physical_gates"),
        ("engine", "engine_binding"),
        ("source", "changed_experiment"),
        ("policy", "policy_binding"),
    ],
)
def test_rejects_evidence_substitution(data, where, error):
    trial = deepcopy(data)
    row = trial["cases"]["PWR10-cc/participant"]
    if where == "bill":
        row["receipt"]["bom"] = "a" * 64
    elif where == "copper":
        row["physical"]["preservation"]["copper"][0]["removed_mm2"] = 3
    elif where == "native":
        row["physical"]["checks"]["native"] = False
    elif where == "engine":
        row["status"] = "unresolved"
    elif where == "source":
        trial["participants"]["PWR10-cc"]["placement"]["used"] += 1
    else:
        trial["policy"] = audit.POLICY
    with pytest.raises(ValueError, match=error):
        validation.compare(F, trial, data)


def test_each_saved_open_matches_one_of_its_own_physical_pairs(data):
    spec = replay.catalog(ROOT / "v47")
    assert {k: len(v[1]) for k, v in spec.items()} == {
        "CTL01-cc/open": 4,
        "PWR10-cc/open": 8,
        "CTL01-pull/open": 4,
        "PWR05-pull/open": 4,
    }
    for name, (saved, choices) in spec.items():
        trial = deepcopy(data)
        row = trial["cases"][name]["physical"]["after"]
        assert row["saved"] == saved
        for checksum, pair in choices.items():
            row["diagnostics"] = checksum
            copy, proof = replay.normalize(trial, spec)
            assert proof[name]["ordered_endpoints"] == pair
            assert row["diagnostics"] == checksum
            assert copy["cases"][name]["physical"]["after"]["diagnostics"] == min(choices)


@pytest.mark.parametrize("key", ["saved", "diagnostics", "status", "wiring", "error"])
def test_unrecognized_open_or_moved_board_even_if_repeated(data, key):
    spec = replay.catalog(ROOT / "v47")
    trial = deepcopy(data)
    fault = trial["cases"]["PWR05-pull/open"]
    if key == "status":
        fault["status"] = "pass"
    elif key == "wiring":
        fault["physical"]["checks"]["wiring"] = False
    elif key == "error":
        fault["physical"]["after"]["violations"]["opens"]["error"] = 2
    else:
        fault["physical"]["after"][key] = "0" * 64
    with pytest.raises(ValueError, match="unrecognized_cut"):
        replay.normalize(trial, spec)


def test_participants_cannot_use_the_exception(data):
    spec = replay.catalog(ROOT / "v47")
    trial = deepcopy(data)
    name = "CTL01-pull/participant"
    value = next(iter(spec[witness.KEY][1]))
    trial["cases"][name]["physical"]["after"]["diagnostics"] = value
    other, _ = replay.normalize(trial, spec)
    assert other["cases"][name] == trial["cases"][name]
    with pytest.raises(ValueError, match="incomplete_readback"):
        validation.scores(F, other)


def test_two_runs_must_be_distinct():
    with pytest.raises(ValueError, match="distinct_replays"):
        archive.compare(ROOT / "v47", [F, F])
