"""Public catalogue arithmetic and local source-pair admission without native executables."""

import json
from hashlib import sha256

import pytest

from copperloop.cli import main
from copperloop.corpus.networks import copy_project, motifs, parse_value
from copperloop.functional.fixture import InvalidArtifact
from copperloop.sense import artifact, audit, solver, validation
from copperloop.sense.brief import TASKS, work_order


@pytest.mark.parametrize(
    ("kind", "label", "result"),
    [
        ("R", "4k7", 4700),
        ("R", "12KΩ", 12000),
        ("R", "2R2", 2.2),
        ("R", "1000", 1000),
        ("C", "22pF", 22e-12),
        ("C", "0.1µF", 1e-7),
        ("C", "4n7", 4.7e-9),
        ("C", ".022 uF", 22e-9),
    ],
)
def test_conservative_units(kind, label, result):
    assert parse_value(kind, label) == pytest.approx(result, rel=1e-12, abs=0)


@pytest.mark.parametrize(
    ("kind", "label"),
    [
        ("C", "104"),
        ("C", "1M"),
        ("R", "0"),
        ("R", "10k 1%"),
        ("X", "33pF"),
        ("R", "10k\n.END"),
        ("R", "NaN"),
        ("C", "1e-6"),
        ("R", "2m"),
        ("C", "-1n"),
    ],
)
def test_ambiguous_units_do_not_enter_admission(kind, label):
    assert parse_value(kind, label) is None


def test_detect_both_divider_and_filter_on_same_sense_node():
    data = [
        dict(ref="R1", nets=["+5V", "sense"]),
        dict(ref="R2", nets=["GND", "sense"]),
        dict(ref="C1", nets=["sense", "GND"]),
    ]
    m = motifs(data)
    assert sorted(row["type"] for row in m) == ["divider", "pull_candidate", "rc"]
    assert all(row["series"] == "R1" and row["signal"] == "sense" for row in m)
    assert motifs([dict(ref="R1", nets=["+5V", "GND"])]) == []


def test_pinned_copy_rejects_extra_rules_and_symlinks(tmp_path):
    src = tmp_path / "base"
    p = src / "family"
    p.mkdir(parents=True)
    data = {"file.kicad_pcb": b"pcb", "file.kicad_sch": b"sch", "file.kicad_pro": b"{}"}
    for k, v in data.items():
        (p / k).write_bytes(v)
    row = {
        "board": "family/file.kicad_pcb",
        "family": "family",
        "hashes": {
            "." + k.split(".")[1]: sha256(v).hexdigest()
            for k, v in data.items()
            if not k.endswith("_sch")
        },
    }
    board, digest = copy_project(src, row, tmp_path / "out")
    assert board.read_bytes() == b"pcb" and len(digest) == 64
    rule = p / "file.kicad_dru"
    rule.write_text("changed")
    with pytest.raises(ValueError, match="digest"):
        copy_project(src, row, tmp_path / "bad")
    rule.unlink()
    (p / "alias").symlink_to(board)
    with pytest.raises(ValueError, match="linked"):
        copy_project(src, row, tmp_path / "bad")


@pytest.mark.parametrize(
    "text",
    [
        '{"R1":"10k","R1":"12k"}',
        '{"R3":"10k"}',
        '{"R1":"10n"}',
        '{"R1":10}',
        '{"R2":"10k\\n.end"}',
        "[]",
        "null",
        "x" * 4097,
    ],
)
def test_changes_cannot_override_other_fields_or_run_commands(text, tmp_path):
    p = tmp_path / "request"
    p.write_text(text)
    with pytest.raises(InvalidArtifact):
        artifact.read_changes(TASKS["N01"], p)
    out = tmp_path / "run"
    assert main(["sense", "grade", "N01", str(p), "--out", str(out)]) == 1
    r = json.loads((out / "grade.json").read_bytes())
    assert r["status"] == "invalid_artifact" and r["measurements"] == []


def test_retain_unchanged_and_hide_reference_labels(tmp_path):
    p = tmp_path / "changes.json"
    p.write_text('{"R1":"18k"}')
    task = TASKS["N01"]
    choices, digest = artifact.read_changes(task, p)
    assert choices == {"R1": "18k", "R2": "100k", "C2": "100n"}
    assert digest == sha256(p.read_bytes()).hexdigest()
    desc = work_order(task)
    assert "R1" not in json.dumps(desc) and "C2" not in json.dumps(desc)
    assert "41" in desc["scope"] and "stock" in desc


@pytest.mark.parametrize(
    ("key", "nominal", "robust", "selected"), [("N01", 33, 21, 84), ("N02", 12, 8, 63)]
)
def test_selection_exact_and_opposite_brief_fails(key, nominal, robust, selected):
    task = TASKS[key]
    stats, rows = validation.selection(task)
    assert stats == dict(
        catalogue=3584, predicted_nominal=nominal, predicted_robust=robust, selected=selected
    )
    assert len({r["id"] for r in rows}) == len(rows) == selected
    for reason, n in [
        ("near_nominal_boundary", 32),
        ("other_negative", 16),
        ("nominal_pass", nominal),
    ]:
        assert sum(reason in r["reasons"] for r in rows) == n
    for arm in validation.ARMS:
        assert sum(arm in r["reasons"] for r in rows) == 1
    values = [validation.control(task, arm) for arm in validation.ARMS]
    _, _, m = solver.margins(task, values)
    assert list(m >= 0) == [False, False, True, True, True, False]


def test_unfinished_or_inconsistent_sense_study():
    study = validation.plan()
    rows = [dict(id=case["id"], status="missing") for case in study["cases"]]
    result = audit.summarize(rows, study)
    assert not result["accepted"] and result["counts"]["missing"] == 147
    assert result["tasks"]["N02"]["controls"]["robust"]["passed"] is None
    with pytest.raises(ValueError, match="sequence"):
        audit.summarize(rows[::-1], study)


def test_alias_requires_unique_names_and_all_terminals():
    from copperloop.corpus.networks import verified_aliases

    pins = {("C1", "1"), ("U1", "4"), ("R2", "2")}
    source = {"x{slash}y": pins}
    target = {"x/y": pins}
    assert verified_aliases(source, target) == {"x{slash}y": "x/y"}
    assert not verified_aliases(source, {"x/y": pins - {("U1", "4")}})
    assert not verified_aliases(source, {"x/y": pins | {("U1", "3")}})
    assert not verified_aliases(source | {"x/y": {("F", "1")}}, target)
    assert not verified_aliases(source, target | {"x{slash}y": set()})
    assert not verified_aliases(source | {"else": {("R2", "2")}}, target)
    assert not verified_aliases({"x{slash}y": {1}}, {"x/y": {1}})
    assert not verified_aliases({"x{backslash}y": pins}, target)
