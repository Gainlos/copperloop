"""Cohort identity, independent reruns and denominator discipline, without CAD access."""

from copy import deepcopy
from pathlib import Path
from shutil import copytree
from types import SimpleNamespace

import pytest

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.intake import fetch, screen
from copperloop.pool import catalog, runner, study

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v39"


def sample(key, sha, split):
    line = dict(id=key, family=catalog.FAMILIES[0], split=split)
    evidence = dict(
        id=key,
        issue=None,
        saved_sha256="c" * 64,
        violations={k: dict.fromkeys(screen.LEVELS, 0) for k in screen.GROUPS},
        structure=dict(
            parts=5,
            linked=5,
            nets=3,
            changed=0,
            differences=0,
            unmatched=0,
            circuit_sha256=sha,
            layout_sha256=sha,
        ),
    )
    return (line, dict(id=key)), evidence


def test_cohort_and_source_metadata():
    runner.pinned(ROOT)
    rows = study.roster(ROOT)
    assert len(rows) == 32
    assert sum(len(e["files"]) for _, e in rows) == 287
    first = catalog.previous(ROOT)
    assert len(first) == 9
    original = [r for r, _ in rows]
    assert original == catalog.assign(list(reversed(original)), first)
    for family in catalog.FAMILIES:
        assert [r["split"] for r in original if r["family"] == family] == ["dev", "holdout"] * 4
    assert all(a["id"] != b["id"] for a in first for b in original)


@pytest.mark.parametrize("field", ["owner", "id", "schematic", "pcb", "blob", "family"])
def test_forbid_duplicates_and_incomplete_sources(field):
    rows = catalog.collection(ROOT)
    old = catalog.previous(ROOT)
    row = rows[0]
    if field == "owner":
        rows[0] = deepcopy(old[0])
        rows[0]["id"] = "TST01"
    elif field == "id":
        row[field] = old[0][field]
    elif field in ("schematic", "pcb"):
        row["git_blobs"][row[field]] = old[0]["git_blobs"][old[0][field]]
    elif field == "blob":
        row["git_blobs"].pop(row["pcb"])
    else:
        row["family"] = "unlisted"
    with pytest.raises(ValueError):
        catalog.assign(rows, old)


def test_source_record_offline_only(tmp_path, monkeypatch):
    row, entry = study.roster(ROOT)[0]
    monkeypatch.setattr(fetch, "_download", lambda *_: pytest.fail("network"))
    with pytest.raises((FileNotFoundError, ValueError)):
        catalog.verify_cache(row, entry, tmp_path)
    entry["files"][0]["git_blob_sha1"] = "0" * 40
    with pytest.raises(ValueError, match="changed_file"):
        catalog.check_entry(entry, row)


def test_only_both_clean_and_independent_can_pair():
    a, one = sample("AAA01", "a" * 64, "dev")
    b, two = sample("BBB01", "b" * 64, "holdout")
    first = [one, two]

    def run(second, prior=()):
        return study.summarize(study.classify([a, b], first, second, prior))

    assert run(first)["structural_pairs"] == [catalog.FAMILIES[0]]
    result = run(first, {"a" * 64})
    assert not result["structural_pairs"] and result["counts"]["dev"] == {"blocked": 1}
    assert result["blockers"] == {"duplicate": 1}
    second = deepcopy(first)
    second[1]["structure"] = one["structure"]
    result = run(second)
    assert result["blockers"] == {"replay": 1, "duplicate": 2}
    assert result["counts"]["holdout"] == {"unresolved": 1}
    assert not result["admitted_tasks"]
    with pytest.raises(ValueError):
        run(first[:1])
    with pytest.raises(ValueError):
        run(first[::-1])


def test_second_pass_failure_and_missing_source_stay_in_denominator():
    a, one = sample("AAA01", "1" * 64, "dev")
    b, two = sample("BBB01", "2" * 64, "holdout")
    b[1]["issue"] = "MissingFile"
    error = dict(id=two["id"], issue="sources")
    failure = deepcopy(one)
    failure["violations"]["drc"]["excluded_error"] = 1
    with pytest.raises(ValueError, match="missing_source"):
        study.classify([a, b], [one, error], [failure, two], set())
    result = study.summarize(study.classify([a, b], [one, error], [failure, error], set()))
    assert result["projects"] == 2 and not result["structural_pairs"]
    assert result["counts"] == {s: {"unresolved": 1} for s in study.SPLITS}
    assert result["blockers"] == {"drc": 1, "replay": 1, "unresolved": 1}
    assert result["records"][1]["acquisition"] == "MissingFile"


def test_pool_native_launcher_offline_harness(monkeypatch, tmp_path):
    source, measurement = sample("AAA01", "a" * 64, "dev")
    monkeypatch.setattr(study, "roster", lambda folder: [source])
    monkeypatch.setattr(catalog, "verify_cache", lambda *_: None)
    monkeypatch.setattr(study.subprocess, "check_output", lambda *a, **k: "sha256:" + "b" * 64)
    monkeypatch.setattr(study.cohort, "staged", lambda *_: measurement)
    out = tmp_path / "fresh"
    study.run(ROOT, tmp_path, "local", out)
    result = parse((out / "measurements.json").read_bytes())
    assert result["rows"] == [measurement] and result["policy"] == runner.PROTOCOL
    with pytest.raises(FileExistsError):
        study.run(ROOT, tmp_path, "local", out)
    with pytest.raises(ValueError, match="distinct"):
        runner.main(SimpleNamespace(archive=ROOT, action="compare", runs=[out, out]))


def test_offline_aggregate_tampering(tmp_path):
    for name in ("v38", "v39"):
        copytree(ROOT.parent / name, tmp_path / name)
    root = tmp_path / "v39"
    report = study.verify(root)
    assert len(report["records"]) == 32 and not report["admitted_tasks"]
    first, second = [parse((root / f"measurements-{i}.json").read_bytes()) for i in (1, 2)]
    with pytest.raises(ValueError, match="execution_identity"):
        study.aggregate(root, first, dict(second, image="sha256:" + "0" * 64))
    (root / "summary.json").write_bytes(canonical(dict(report, admitted_tasks=1)))
    with pytest.raises(ValueError, match="summary_changed"):
        study.verify(root)
    (root / "measurements-2.json").write_bytes(canonical(second) + b" ")
    with pytest.raises(ValueError, match="measurement_changed"):
        study.verify(root)
    rows = catalog.collection(root)
    rows[0]["split"] = "holdout"
    (root / "sources.json").write_bytes(canonical(rows))
    with pytest.raises(ValueError, match="changed_split"):
        catalog.collection(root)
    with pytest.raises(ValueError, match="source_plan_changed"):
        runner.pinned(root)
    pins = parse((root / "source-plan.lock").read_bytes())
    pins["sources.json"] = digest(canonical(rows))
    (root / "source-plan.lock").write_bytes(canonical(pins))
    (root / "protocol.json").write_bytes(canonical(study.policy(root)))
    with pytest.raises(ValueError, match="unexpected_pool"):
        runner.pinned(root)


def test_inventory_license_evidence_matches_pinned_bytes():
    source_table = {r["id"]: r for r in catalog.previous(ROOT) + catalog.collection(ROOT)}
    data = parse((ROOT / "licensing.json").read_bytes())
    assert data["projects"].keys() == source_table.keys()
    files = {
        record["id"]: {item["path"]: item["sha256"] for item in record["files"]}
        for folder in (ROOT.parent / "v38", ROOT)
        for record in (
            parse((folder / "source-lock.json").read_bytes())["sources"]
            if folder != ROOT
            else parse((folder / "source-lock.json").read_bytes())
        )
    }
    for key, source in source_table.items():
        claimed = data["projects"][key]
        assert claimed["repo"] == source["repo"] and claimed["commit"] == source["commit"]
        assert claimed["scope"] in ("project_wide", "hardware_named")
        for name in ("license", "readme"):
            document = claimed["documents"][name]
            assert document["sha256"] == files[key][document["path"]]
            assert document["url"].startswith(
                f"https://github.com/{source['repo']}/blob/{source['commit']}/"
            )
    result = study.verify(ROOT)
    assert result["counts"] == {
        "dev": {"blocked": 10, "structural": 6},
        "holdout": {"blocked": 9, "structural": 7},
    }
    assert result["structural_pairs"] == ["digital_controller", "power", "sensing_interface"]
