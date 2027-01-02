"""No private tasks, provider calls or native binaries are needed here."""

import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind import ac, baselines, grade, kit, vault
from copperloop.blind.workorder import DEV, canonical, check, parse
from copperloop.design.contract import BLANK
from copperloop.functional import spice
from copperloop.functional.fixture import InvalidArtifact

DEMO = Path(__file__).resolve().parents[1] / "docs/evaluation/v33/demo"


def test_portable_kit_in_empty_directory(tmp_path):
    files = kit.bundle(DEV)
    assert set(files) == {"instruction.md", "requirements.json", "cad.py", "design.json"}
    assert parse(files["design.json"]) == BLANK
    assert all(
        token not in files["cad.py"]
        for token in (b"choose(", b"qualify(", b"witness", b"import copperloop")
    )
    kit.write(tmp_path / "kit", files)
    assert vault.read_task(tmp_path / "kit") == DEV
    raw = (DEMO / "design.json").read_bytes()
    (tmp_path / "source.json").write_bytes(raw)
    subprocess.run(
        [sys.executable, "-I", "-S", "kit/cad.py", "source.json", "delivery"],
        check=True,
        cwd=tmp_path,
    )
    delivery = grade.snapshot(tmp_path / "delivery")
    assert delivery == kit.artifacts("T00", raw) == grade.snapshot(DEMO)


@pytest.mark.parametrize("name", kit.FILES)
@pytest.mark.parametrize("fault", ["missing", "extra_bytes", "symlink"])
def test_partial_or_changed_delivery_is_not_repaired(tmp_path, name, fault, monkeypatch):
    monkeypatch.setattr(grade, "engines", lambda: pytest.fail("invoked native tools"))
    source = tmp_path / "source"
    kit.write(source, grade.snapshot(DEMO))
    item = source / name
    if fault == "extra_bytes":
        item.write_bytes(item.read_bytes() + b"x")
    else:
        item.unlink()
        if fault == "symlink":
            item.symlink_to(DEMO / name)
    r = grade.grade(DEV, source, tmp_path / "out")
    assert r["status"] == "invalid_artifact" and r["passed"] is False


def test_error_and_unlinked_delivery(tmp_path, monkeypatch):
    def fail():
        raise spice.SimulatorError("ngspice_missing")

    monkeypatch.setattr(grade, "engines", fail)
    src = tmp_path / "delivery"
    kit.write(src, grade.snapshot(DEMO))
    result = grade.grade(DEV, src, tmp_path / "logs")
    assert result["passed"] is None and result["status"] == "runtime_error"
    (src / "submission.kicad_pro").write_text("{}")
    with pytest.raises(InvalidArtifact):
        grade.snapshot(src)


def test_catalogue_limit_and_duplicate_keys():
    data = parse((DEMO / "design.json").read_bytes())
    data["bom"]["C1"] = "1u"
    with pytest.raises(InvalidArtifact, match="catalogue"):
        kit.artifacts("T00", canonical(data))
    with pytest.raises(ValueError, match="duplicate_key"):
        parse(b'{"id":"T00","id":"T01"}')


def test_brief_rejects_non_numbers_and_unsafe_identifiers():
    for value in [False, float("inf"), -2, "1\n.invalid"]:
        task = deepcopy(DEV)
        task["cases"][0]["load"] = value
        with pytest.raises(ValueError):
            check(task)
    with pytest.raises(ValueError):
        kit.bundle(dict(DEV, id='T00"'))


def test_nodal_sign_and_phase():
    # Opposing ideal sources cancel. Same sign sees a 2:1 divider with load.
    nets = {"R1": ["VIN", "OUT"], "R2": ["A", "OUT"]}
    values = {"R1": 1000, "R2": 1000}
    case = dict(vin=1, aux=-1, hz=1000, load=1000)
    assert ac.predict("mix", case, nets, values)["out"] == pytest.approx(0)
    case["aux"] = 1
    assert ac.predict("mix", case, nets, values)["out"] == pytest.approx(2 / 3)
    assert not grade.connected(nets | {"R3": ["B", "GND"], "C1": ["GND", "B"]})


def test_frozen_inputs_and_no_hindsight(tmp_path, monkeypatch):
    # Public synthetic stubs exercise custody only. Native qualification is separate.
    root = tmp_path / "input"
    for key, family in zip(vault.IDS, ("mix", "split"), strict=True):
        task = deepcopy(DEV)
        task.update(id=key, source="stub-" + family, title=family, brief=family, family=family)
        for i, c in enumerate(task["cases"]):
            c["hz"] += 1 if family == "mix" else 2
            c["checks"] = {"out": [0, 2]}
            if family == "mix":
                c["aux"] = i % 2
            else:
                c["checks"]["a"] = [0, 2]
        first = baselines.choose(task, "fixed")
        second = deepcopy(first)
        second["netlist"]["R3"] = ["OUT", "GND"]
        second["bom"]["R3"] = "1k"
        second["place"]["R3"] = [8, 21, "H"]
        kit.write(
            root / key,
            {
                "public.json": canonical(task),
                "first.json": canonical(first),
                "second.json": canonical(second),
            },
        )
    folder = tmp_path / "custodian"

    def fake(task, designs, folder):
        return {"fixture": "unit"}

    monkeypatch.setattr(vault, "qualify", fake)
    lock = tmp_path / "release.json"
    lock.write_bytes(canonical(vault.freeze(root, folder)))
    assert vault.verify(folder, lock) == {"H01": "sealed", "H02": "sealed"}
    with pytest.raises(ValueError, match="requires_issued"):
        vault.issued_task(folder, lock, "H01")
    with pytest.raises(ValueError, match="external_lock"):
        vault.verify(folder, folder / "lock.json")
    vault.issue(folder, lock, "H01", tmp_path / "participant")
    assert vault.issued_task(folder, lock, "H01")["id"] == "H01"
    assert set(p.name for p in (tmp_path / "participant").iterdir()) == kit.bundle(DEV).keys()
    with pytest.raises(ValueError, match="already_exposed"):
        vault.issue(folder, lock, "H01", tmp_path / "second")
    vault.retire(folder, lock, "H01")
    with pytest.raises(ValueError, match="requires_issued"):
        vault.issued_task(folder, lock, "H01")
    assert vault.verify(folder, lock) == {"H01": "retired", "H02": "sealed"}
    (folder / "H02/public/cad.py").write_bytes(b"# changed")
    with pytest.raises(ValueError, match="private_drift"):
        vault.verify(folder, lock)


def test_same_design_relabelled_is_one_witness():
    d = baselines.choose(DEV, "fixed")
    other = deepcopy(d)
    other["netlist"]["R7"] = other["netlist"].pop("R1")[::-1]
    assert vault._shape(d) == vault._shape(other)


def test_baseline_does_not_need_a_private_fixture():
    for family in ("mix", "split", "bridge"):
        public = deepcopy(DEV)
        public["family"] = family
        if family == "mix":
            for c in public["cases"]:
                c.update(aux=-1, checks={"out": [0.1, 0.7]})
        for arm in ("fixed", "search"):
            proposal = baselines.choose(public, arm)
            assert grade.connected(proposal["netlist"])
            assert kit.artifacts("T00", canonical(proposal))["bom.csv"]
