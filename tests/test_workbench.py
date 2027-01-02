"""Public T00 only. All board mutations happen in isolated development directories."""

import argparse
import shutil

import pytest

from copperloop.blind import kit
from copperloop.blind.workorder import DEV, canonical, digest, parse
from copperloop.workbench import checks, runner

native = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="Requires KiCad 10")


def command(*args):
    parser = argparse.ArgumentParser()
    runner.arguments(parser.add_subparsers(dest="command", required=True))
    return runner.main(parser.parse_args(["workbench", *map(str, args)]))


@pytest.fixture
def cases(tmp_path):
    root = tmp_path / "cases"
    assert command("fixtures", "--out", root) == 0
    return root


def snapshot(root):
    return {p.name: p.read_bytes() for p in root.iterdir()}


@native
@pytest.mark.parametrize(
    ("case", "code", "example"),
    [
        ("clean", None, None),
        ("short", "shorting_items", "tracks[4] segment 1 [GND] B.Cu"),
        ("clearance", "clearance", "R2.1 [VIN]"),
        ("open", "unconnected_items", "J3.1 [A]"),
    ],
)
def test_real_physical_controls(cases, tmp_path, capsys, case, code, example):
    delivery = cases / case
    before = snapshot(delivery)
    run = tmp_path / "run"
    capsys.readouterr()
    assert command("preflight", delivery, "--out", run) == int(bool(code))
    output = parse(capsys.readouterr().out)
    receipt = parse((run / checks.RECEIPT).read_bytes())
    assert set(snapshot(run)) == checks.EVIDENCE
    assert receipt["checks"].keys() == {"erc", "drc", "connectivity", "parity"}
    assert receipt["binding"]["files_sha256"] == {k: digest(v) for k, v in before.items()}
    assert receipt["binding"]["public_kit_sha256"] == kit.bundle_id(DEV)
    assert receipt["binding"]["kicad_version"].startswith("10.")
    assert receipt["binding_sha256"] == digest(canonical(receipt["binding"]))
    for name, expected in receipt["evidence_sha256"].items():
        assert digest((run / name).read_bytes()) == expected
    assert (run / checks.SAVED).read_bytes() != before[kit.PCB]
    assert output["issues"] == receipt["issues"]
    if code:
        assert output["status"] == "issues"
        issue = next(row for row in output["issues"] if row["code"] == code)
        assert example in issue["example"] and issue["fix"] and issue["count"] > 0
    else:
        assert output["status"] == "clean"
        assert not any(receipt["checks"].values())
    assert command("verify", delivery, run) == int(bool(code))
    assert parse(capsys.readouterr().out) == output
    assert snapshot(delivery) == before


@native
def test_replay_rejects_forged_evidence_and_edited_source(cases, tmp_path):
    delivery, run = cases / "clean", tmp_path / "run"
    public = tmp_path / "public"
    kit.write(public, kit.bundle(DEV))
    (public / "design.json").write_bytes((delivery / "design.json").read_bytes())
    checks.preflight(delivery, run, kit_dir=public)
    original = snapshot(run)
    forged = parse(original[checks.RECEIPT])
    forged["status"] = "issues"
    (run / checks.RECEIPT).write_bytes(canonical(forged))
    with pytest.raises(ValueError, match="Stale or altered"):
        checks.verify(delivery, run)
    # Rehashing a modified report cannot substitute for fresh KiCad verification.
    forged["status"] = "clean"
    forged["evidence_sha256"]["drc.json"] = digest(b"{}")
    (run / "drc.json").write_bytes(b"{}")
    (run / checks.RECEIPT).write_bytes(canonical(forged))
    with pytest.raises(ValueError, match="Stale or altered"):
        checks.verify(delivery, run)
    for name, data in original.items():
        (run / name).write_bytes(data)
    # Keeping all three generated artifacts identical must still invalidate the receipt.
    with (delivery / "design.json").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="Stale or altered"):
        checks.verify(delivery, run)
    (public / "requirements.json").write_text("{}")
    with pytest.raises(ValueError, match="Public T00 kit mismatch"):
        checks.verify(delivery, run, kit_dir=public)


@pytest.mark.parametrize("name", kit.FILES)
def test_untrusted_delivery_rejected_before_native_execution(cases, tmp_path, monkeypatch, name):
    delivery = cases / "clean"
    path = delivery / name
    path.write_bytes(b"bad data")
    monkeypatch.setattr(checks, "kicad", lambda *_a, **_kw: pytest.fail("untrusted input"))
    with pytest.raises(ValueError):
        checks.preflight(delivery, tmp_path / "run")
    assert not (tmp_path / "run").exists()


def test_no_sidecars_links_or_nested_output(cases, tmp_path):
    delivery = cases / "clean"
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="outside"):
        checks.preflight(delivery, delivery / "run")
    sidecar = delivery / "submission.kicad_pro"
    sidecar.write_text("{}")
    with pytest.raises(ValueError, match="exactly"):
        checks.preflight(delivery, out)
    sidecar.unlink()
    bom = delivery / kit.BOM
    outside = bom.rename(tmp_path / kit.BOM)
    bom.symlink_to(outside)
    with pytest.raises(ValueError, match="regular"):
        checks.preflight(delivery, out)
    bom.unlink()
    bom.hardlink_to(outside)
    with pytest.raises(ValueError, match="regular"):
        checks.preflight(delivery, out)
    assert not out.exists()


def test_reject_modified_public_writer_and_wrong_tool_version(cases, tmp_path, monkeypatch):
    delivery, out = cases / "clean", tmp_path / "run"
    public = tmp_path / "public"
    kit.write(public, kit.bundle(DEV))
    (public / "cad.py").write_text("raise AssertionError()")
    with pytest.raises(ValueError, match="cad.py"):
        checks.preflight(delivery, out, kit_dir=public)
    monkeypatch.setattr(checks, "kicad", lambda *_a, **_kw: "9.0.7")
    with pytest.raises(RuntimeError, match="Expected KiCad 10"):
        checks.preflight(delivery, out)
    assert not out.exists()


def test_parity_mandatory_and_findings_block_clean():
    drc = dict(
        source=kit.PCB,
        kicad_version="10.0.0",
        coordinate_units="mm",
        included_severities=["warning", "error", "exclusion"],
        violations=[],
        unconnected_items=[],
        ignored_checks=[],
    )
    with pytest.raises(ValueError, match="schematic_parity"):
        checks._report(canonical(drc), kit.PCB, "10.0.0", {})
    drc["schematic_parity"] = [dict(type="footprint_mismatch", severity="error", items=[])]
    report = checks._report(canonical(drc), kit.PCB, "10.0.0", {})
    assert checks._feedback(report["stages"])[0]["stage"] == "parity"
