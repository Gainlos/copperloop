"""No original PCBA-Bench packages are required for these comparisons."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.portability import archive, compare, handoff, runner, study

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "docs/evaluation/v63"
EXT = P.parent / "external"
A = "first-three.json"
B = "additional-seven.json"
DOCK = "rf-dock-v0.1-design"
KTL = "ht-ktl-v2.0-upgrade"


@pytest.fixture(scope="module")
def ledger():
    return archive.load(P)["ledger"]


def fetch(name=B):
    return runner.incoming(EXT / name)


def batch():
    return json.loads((P / "measurements.json").read_bytes())


def test_public_archive(monkeypatch):
    monkeypatch.setattr(study, "run", None)
    data = archive.load(P)
    t = data["totals"]
    assert t["complete"] and t["marker_status"] == {"confirmed": 10}
    assert t["model_calls"] == t["fresh_official"] == t["fresh_transfers"] == 0
    assert t["historical"] == dict(
        tasks=10,
        attempts=20,
        empty_zero=8,
        reference_full=3,
        paired=3,
        matched=11,
        partial=2,
        missing=7,
    )
    assert t["landlock_38"] == {"observed": 9, "paired": 2}
    assert t["root"] == dict(declared=6, paired=3, explicit_requirement=1)
    assert {k: v["paired"] for k, v in t["by_category"].items()} == dict(
        design=2, change=0, upgrade=1
    )
    assert (
        runner.run(SimpleNamespace(action="inspect", archive=P, task=DOCK))["marker"]["target"]
        == "/app/output"
    )
    with pytest.raises(ValueError):
        runner.run(SimpleNamespace(action="inspect", archive=P, task="../version"))


@pytest.mark.parametrize("name,count", [(A, 3), (B, 7)])
def test_same_fields_only(ledger, name, count):
    result = compare.compare(ledger, fetch(name))
    assert len(result["rows"]) == count and len(result["omitted"]) == 10 - count
    assert result["previous_pairs"] == 3 and result["admitted"] == result["official_runs"] == 0
    for row in result["rows"].values():
        assert row["previous"] == row["incoming"] and row["changed"] == []
        assert not row["eligible"] and row["comparability"] == "same_recorded_fields"
        assert row["partial_environment"] is (name == A)


def test_untrusted_pair(ledger):
    f = fetch(A)
    f["results"][:] = f["results"][:1]
    row = f["results"][0]
    row["runs"][1].update(reward=1, matched=True)
    diff = compare.compare(ledger, f)
    r = diff["rows"][row["task"]]
    assert r["changed"] == ["reference"] and r["pair_matches"] and not r["eligible"]
    assert diff["admitted"] == 0
    row["runs"][1].pop("matched")
    with pytest.raises(ValueError):
        compare.compare(ledger, f)


@pytest.mark.parametrize(
    "path,value,expected",
    [
        (("runtime_user",), "1200:1200", "runtime_user"),
        (("docker_engine",), "28.11.7", "docker_engine"),
        (("platform",), "linux/arm64", "platform"),
        (("results", 0, "image"), "sha256:" + "1" * 64, "image"),
        (("results", 0, "tools", "ngspice"), "absent", "tools.ngspice"),
        (("results", 0, "zip_sha256"), "2" * 64, "zip_sha256"),
        (("revision",), "3" * 40, "revision"),
    ],
)
def test_changes(ledger, path, value, expected):
    f = fetch(A)
    r = f
    for k in path[:-1]:
        r = r[k]
    r[path[-1]] = value
    diff = compare.compare(ledger, f)["rows"][f["results"][0]["task"]]
    changed = expected in ("revision", "zip_sha256")
    assert diff["comparability"] == ("changed_task" if changed else "changed_environment")
    assert expected in diff["task_fields" if changed else "environment_fields"]


@pytest.mark.parametrize(
    "name", ["diagnostics.json", "runtime.json", "ht-fer-setup.json", "inventory.json"]
)
def test_no_role_substitution(ledger, name):
    with pytest.raises(ValueError):
        compare.compare(ledger, fetch(name))


@pytest.mark.parametrize(
    "attack",
    [
        "repeated",
        "missing",
        "nan",
        "bool",
        "absent_as_zero",
        "message",
        "path",
        "uid",
        "errno",
        "context_sha256",
        "zip_sha256",
        "image",
        "foreign_diagnostic",
        "partial_probe",
        "repeat_markers",
    ],
)
def test_formal_mutations(ledger, attack):
    f = fetch()
    rows = f["results"]
    r = rows[1]
    fail = r["runs"][-1]
    if attack == "repeated":
        rows.append(deepcopy(r))
    elif attack == "missing":
        r["runs"].pop()
    elif attack == "nan":
        fail["seconds"] = float("nan")
    elif attack == "bool":
        rows[0]["runs"][0]["reward"] = False
    elif attack == "absent_as_zero":
        fail["reward"] = 0
    elif attack == "message":
        fail["error"] = "unknown arbitrary output"
    elif attack == "path":
        r["target"] = "/app/output"
    elif attack == "uid":
        r["runtime_uid"] = 0
    elif attack == "errno":
        r.update(landlock_abi=1, landlock_errno=0.0)
    elif attack in ("context_sha256", "zip_sha256", "image"):
        r[attack] = next(i[attack] for i in rows if i[attack] != r[attack])
    elif attack == "foreign_diagnostic":
        r["runs"][-1] = next(i["runs"][-1] for i in rows if i["task"] == KTL)
    elif attack == "partial_probe":
        r.pop("landlock_abi")
    else:
        fail["diagnostic_markers"] = ["failed to map segment"] * 2
    with pytest.raises(ValueError):
        compare.compare(ledger, f)


def test_marker_scope(ledger, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from ci import pcba_public_controls

    image = batch()["image"]
    for task, row in ledger["tasks"].items():
        target = row["target"]
        payload = handoff._marker(image, task, target)
        files = pcba_public_controls.submission(handoff._archive(payload), target)
        assert list(files) == [target[1:] + "/marker.txt"]
        assert next(iter(files.values()))[0] == payload


def test_marker_outcomes():
    a, b = batch(), batch()
    b["results"][DOCK] = dict(status="unresolved", issue="timeout")
    assert archive.compare(P, a, b)["transport"][DOCK]["status"] == "disputed"
    t = archive.compare(P, b, b)["totals"]
    assert (
        t["historical"]["paired"] == 3
        and not t["complete"]
        and t["marker_status"]["unresolved"] == 1
    )
    b["results"][DOCK] = a["results"][KTL]
    with pytest.raises(ValueError):
        archive.compare(P, a, b)
    del b["results"][DOCK]
    with pytest.raises(ValueError):
        archive.compare(P, a, b)
    with pytest.raises(ValueError):
        archive.paired(P, (P, P / ".." / P.name))


@pytest.mark.parametrize("raw", [b'{"a":1,"a":0}', b" " * 65537, b"[" * 5000 + b"]" * 5000])
def test_import_boundary(tmp_path, raw):
    p = tmp_path / "copy"
    p.write_bytes(raw)
    with pytest.raises(ValueError):
        runner.incoming(p)
    link = tmp_path / "link"
    link.symlink_to(p)
    with pytest.raises(ValueError):
        runner.incoming(link)
