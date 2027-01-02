"""Controls, scoring errors and repeatability on public series, no provider or Docker."""

import io
import json
import tarfile
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.docking import archive, candidate, contract, delivery, design, diagram

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v72"


@pytest.fixture()
def policy():
    return contract.read(ROOT, archive.POLICY)


def test_code_identity(policy):
    assert policy["verifier_declared"] == "root" and policy["uid"] == 65532
    assert {x["name"] for x in policy["receipt"]["files"]} == set(delivery.NAMES)
    assert len(policy["visible"]) == 15
    assert all(f.startswith("/app/given/") or f == "/tmp/instruction.md" for f in policy["visible"])
    assert set(delivery.CODE) == {"design.py", "diagram.py", "layout.py", "delivery.py"}
    assert policy["checks"][0]["version"] == "9.0.8"
    assert policy["checks"][1]["drc"]["warning"] == {"lib_footprint_mismatch": 13}
    for row in policy["checks"]:
        assert row["refilled"] and not row["drc"]["error"] and not row["erc"]["error"]
        assert row["unconnected"] == row["parity"] == 0
    assert design.target() == dict(
        address=72, config=0x0AC3, shunt_ohm=0.2, polarity=1, bits=12, fs_V=0.256
    )


@pytest.mark.parametrize(
    "bad",
    [
        b"false",
        b"[]",
        b"[1,1,1]",
        b"[0.1,0.2]",
        b"[true,1]",
        b'["0",0]',
        b"[NaN,NaN]",
        b"[1,1.1]",
        b"[-1,0]",
        b'["log"]\n[0,0]',
        b"{}\n[]\n[0,0]",
    ],
)
def test_external_reward_is_a_pair(bad):
    with pytest.raises(ValueError):
        contract.reward(bad, ())


def test_partial_score_and_hints():
    assert contract.reward(b'["timeout"]\n[0.33,0.3300001]', ("timeout",)) == dict(
        hints=["timeout"], reward=0.33, pair=[0.33, 0.3300001]
    )


def scripted(policy):
    runs = [
        dict(arm=k, status="scored", reward=v, pair=[v, v], hints=[], elapsed_ms=3)
        for k, v in zip(contract.ARMS, (0.0, 1.0, 0.45), strict=True)
    ]
    runs[2].update(binding=policy["receipt"]["binding_sha256"], checks=deepcopy(policy["checks"]))
    return dict(policy=archive.POLICY, tools=list(archive.TOOLS), runs=runs)


def test_offline_capability_limit(policy):
    row = scripted(policy)
    other = deepcopy(row)
    assert archive.aggregate([row, other], policy)["repeat_agreement"]
    other["runs"][0].update(pair=[1, 1], reward=1.0)
    changes = archive.aggregate([row, other], policy)
    assert changes["calibrations"] == 1 and not changes["complete"]
    assert changes["products"] == 1 and not changes["blind_tasks"]
    assert changes["batches"][1]["example"] == 0.45
    other["runs"][2] = dict(
        arm="independent", reward=None, status="timeout", elapsed_ms=3, phase="producer"
    )
    changes = archive.aggregate([row, other], policy)
    assert changes["observed"] == 5
    assert changes["batches"][1]["example"] is None
    other["runs"][2]["reward"] = 0.0
    with pytest.raises(ValueError):
        archive.summarize(other, policy)


@pytest.mark.parametrize(
    "where",
    [
        "role",
        "copy",
        "float",
        "bad_start",
        "tool",
        "identity",
        "native",
        "unknown",
        "extra",
        "duration",
        "pair",
        "reorder",
        "binding",
        "no_receipt",
    ],
)
def test_hidden_changes(policy, where):
    row = scripted(policy)
    a, b, c = row["runs"]
    if where == "role":
        c.update(arm="reference")
    if where == "copy":
        a.update(binding="fake")
    if where == "float":
        b.update(reward=True)
    if where == "bad_start":
        a.update(status="runtime")
    if where == "tool":
        row["tools"][0] = "different"
    if where == "identity":
        row.update(policy="x" * 64)
    if where == "native":
        c["checks"][0].update(parity=1)
    if where == "unknown":
        c.update(status="succeeded")
    if where == "extra":
        row.update(labels=[])
    if where == "duration":
        b.update(elapsed_ms=False)
    if where == "pair":
        c["pair"] = [0.45, 0.55]
    if where == "reorder":
        row["runs"].reverse()
    if where == "binding":
        c.update(binding="0" * 64)
    if where == "no_receipt":
        c.pop("binding")
    with pytest.raises(ValueError):
        archive.summarize(row, policy)


def receipt(payload):
    b = io.BytesIO()
    with tarfile.open(mode="w", format=tarfile.USTAR_FORMAT, fileobj=b) as t:
        header = tarfile.TarInfo("sym-lib-table")
        header.size = len(payload)
        t.addfile(header, io.BytesIO(payload))
    return b.getvalue()


def test_project_relative_library_only():
    candidate.receive(receipt(diagram.TABLE.encode()))
    with pytest.raises(ValueError):
        candidate.receive(receipt(diagram.TABLE.replace("${KIPRJMOD}", "/tmp").encode()))


def test_guest_never_receives_evaluator(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[2]))
    from ci import pcba_dock as driver

    data = driver.payload(b"sample", {})
    with tarfile.open(mode="r:", fileobj=io.BytesIO(data)) as tar:
        assert set(tar.getnames()) == set(delivery.CODE) | {"instruction.md", "visible.json"}
        assert tar.extractfile("instruction.md").read() == b"sample"
        assert json.load(tar.extractfile("visible.json")) == {}
    assert "/solution" not in driver.PRODUCE and "/tests" not in driver.PRODUCE


def test_frozen_external_evidence():
    from copperloop.docking.dashboard import render

    plan, data = archive.load(ROOT)
    report = data["aggregate"]
    assert report["repeat_agreement"] and report["calibrations"] == 2
    assert report["observed"] == report["attempts"] == 6
    assert report["model_calls"] == report["blind_tasks"] == 0
    assert [b["scores"] for b in report["batches"]] == [[0, 1, 0.29]] * 2
    assert data["readback"]["adc"]["lsb_ua"] == 625
    page = render(plan, data)
    assert "0.29" in page and page.count('class="item"') == 6 and page.count("<li>") == 7
    assert "https:" not in page and "http:" not in page


def test_never_rebind_project(tmp_path, policy):
    for name in delivery.NAMES:
        (tmp_path / name).write_bytes(b"replacement")
    with pytest.raises(ValueError, match="project_hash"):
        archive.project(tmp_path, policy)
    (tmp_path / "extra").write_bytes(b"")
    with pytest.raises(ValueError, match="project_files"):
        archive.project(tmp_path, policy)


def test_public_driver_hashes(policy):
    root = ROOT.parents[2]
    for name, sha in policy["drivers"].items():
        assert contract.digest((root / "ci" / name).read_bytes()) == sha
