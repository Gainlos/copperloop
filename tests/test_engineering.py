"""Public kit isolation, exact delivered bytes and paired regression accounting."""

import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, parse
from copperloop.engineering import audit, rail, review, writer
from copperloop.expansion import physical, runner, spec
from copperloop.revision import core

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v37"
native = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="requires KiCad 10")
demos = Path("/usr/share/kicad/demos")


@pytest.fixture
def kit(tmp_path):
    path = tmp_path / "P01"
    runner.export(path)
    return path


@pytest.fixture
def clean(kit, tmp_path):
    folder = tmp_path / "candidate"
    review.propose(kit, folder)
    return folder


def test_public_export_and_patch_scope(kit, clean, tmp_path):
    key, original, req = review.kit(kit)
    assert key == "P01"
    candidate = review.patch(key, clean, original)
    p = physical.parse(candidate["patch.json"])
    report = rail.check(req, p)
    assert report["status"] == "clean"
    assert sum(r["corners"] for r in report["requirements"]) == 3965
    assert all(r["outside"] == 0 for r in rail.check(req, p, steps=16)["requirements"])
    under = rail.route(req, "VIN", "330R", "100n")
    assert "accessory_fault.isupply.100us" in rail.check(req, under)["issues"]
    with pytest.raises(ValueError, match="protected_destination"):
        review.propose(kit, kit / "scratch")
    (clean / "bom.csv").write_text("unpermitted")
    with pytest.raises(ValueError, match="changes_outside"):
        review.patch(key, clean, original)
    (kit / "requirements.json").write_text("{}")
    with pytest.raises(ValueError, match="pristine"):
        review.kit(kit)


def test_public_compiler_equivalent_to_host_but_independent_of_controls(
    kit, clean, tmp_path, monkeypatch
):
    req = review.kit(kit)[2]
    p = physical.parse((clean / "patch.json").read_bytes())
    host = tmp_path / "host"
    host.mkdir()
    physical.create(p, host)

    def forbidden():
        raise AssertionError("old controls accessed")

    monkeypatch.setattr(spec, "base", forbidden)
    local = tmp_path / "client"
    local.mkdir()
    writer.create(req, p, local)
    assert review.files(local) == review.files(host)
    again = tmp_path / "again"
    review.propose(kit, again)
    assert review.files(again) == review.files(clean)


def test_invalid_project_or_link_cannot_be_proposed(kit, tmp_path):
    (kit / "extra").symlink_to(kit / "patch.json")
    with pytest.raises(ValueError, match="linked"):
        review.propose(kit, tmp_path / "candidate")
    assert not (tmp_path / "candidate").exists()


@native
def test_native_controlled_rail_revision(kit, clean, tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "base", lambda: pytest.fail("control archive used"))
    original = review.files(kit)
    result = review.review(kit, kit, clean)
    assert result.before["status"] == "issues" and result.after["status"] == "clean"
    assert result.after["checks"]["preserved"]
    run = tmp_path / "run"
    token = core.stage(result, run)["approval_sha256"]
    changed = tmp_path / "mutated"
    patch = parse((clean / "patch.json").read_bytes())
    patch["tracks"].pop()
    core._write_snapshot(changed, {"patch.json": canonical(patch)})
    blocked = review.review(kit, kit, changed)
    assert blocked.after["electrical_scope"] == "blocked_by_project"
    assert "opens" in blocked.after["issues"] and not blocked.after["requirements"]
    with pytest.raises(ValueError, match="stale_review"):
        core.decide(blocked, run, tmp_path / "stale", approval=token)
    receipt = core.decide(review.review(kit, kit, clean), run, tmp_path / "release", approval=token)
    assert receipt["status"] == "adopted"
    assert review.files(tmp_path / "release") == result.candidate
    core.revert(run, tmp_path / "restored", approval=token)
    assert review.files(tmp_path / "restored/project") == review.files(kit / "project")
    assert review.files(kit) == original


@native
@pytest.mark.parametrize("fault", ["manifest", "netlist"])
def test_native_reject_wrong_compilation(kit, clean, monkeypatch, fault):
    create = writer.create

    def corrupt(req, patch, path):
        modified = deepcopy(patch)
        if patch and fault == "netlist":
            modified["bom"]["C3"] = "100n"
        create(req, modified, path)
        if patch and fault == "manifest":
            (path / "bom.csv").write_text("reference,stock_label\n")

    monkeypatch.setattr(writer, "create", corrupt)
    item = review.review(kit, kit, clean)
    assert not item.after["checks"][fault]
    assert item.after["electrical_scope"] == "blocked_by_project"


@pytest.mark.skipif(
    not (demos.is_dir() and shutil.which("kicad-cli")), reason="requires KiCad demo boards"
)
def test_native_k01_preserves_projects_and_rejects_swaps(tmp_path):
    from copperloop.replacement import grade, study

    kit = tmp_path / "kit"
    grade.export(demos, kit, study.assignment("unchanged"))
    candidate = tmp_path / "candidate"
    review.propose(kit, candidate)
    record = review.review(kit, kit, candidate)
    assert record.after["status"] == "clean"
    assert record.before["issues"] == ["stock.ORIG"]
    delta = {k for k in record.candidate if record.candidate[k] != record.original[k]}
    assert delta == {"bom.csv", "placements.csv"}
    board = next((kit / "L01").glob("*.kicad_pcb"))
    board.write_bytes(board.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="pristine"):
        review.review(kit, kit, candidate)


def test_reconcile_independent_measurements_and_reject_changes(tmp_path):
    summary = audit.load(ARCHIVE)
    assert len(summary["trials"]) == 10 and len(summary["evidence"]) == 8
    assert summary["totals"]["safety"] == dict(cases=2, prevented=2, unresolved=0)
    for task in ("P01", "K01"):
        total = summary["totals"][task]
        assert (
            total["initial_pass"],
            total["final_pass"],
            total["repaired"],
            total["regressed"],
        ) == (1, 4, 3, 0)
    closure = parse((ARCHIVE / "closure.json").read_bytes())
    evidence = parse((ARCHIVE / "measurements.json").read_bytes())
    before = deepcopy(closure)
    before["trials"][0]["outcome"] = "blocked"
    evidence["closure"] = audit.digest(canonical(before))
    with pytest.raises(ValueError, match="decision_receipt"):
        audit.calculate(before, evidence)
    evidence["closure"] = audit.digest(canonical(closure))
    evidence["records"]["P01/open"]["data"]["record"]["board"]["gates"]["drc"] = True
    with pytest.raises(ValueError):
        audit.calculate(closure, evidence)
    audit.render(summary, tmp_path / "report.html")
    assert "__DATA__" not in (tmp_path / "report.html").read_text()
