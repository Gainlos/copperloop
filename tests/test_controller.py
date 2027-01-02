"""The controller is a bounded byte interpreter. It never executes participant binaries."""

import json
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.firmware import audit, behavior, cpu, spec, study, waveform

ARCHIVE = Path(__file__).parents[1] / "docs/evaluation/v18/controls"


@pytest.mark.parametrize("policy", spec.POLICIES)
def test_trusted_llvm_text_matches_reference_on_every_adc_code(policy):
    program = cpu.decode(study.code(policy))
    for adc in range(1024):
        for state in range(6):
            value, n = cpu.step(program, adc, state)
            assert value == study.scalar(policy, adc, state)
            assert 1 <= n <= cpu.STEPS


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        (b"", "invalid_firmware_hex"),
        (b"67800000\x00", "invalid_firmware_hex"),
        (b"67800000" * 65, "invalid_firmware_hex"),
        (b"13050000", "no_return"),
        (b"9300000067800000", "return_address_is_reserved"),
        (b"7300000067800000", "unsupported_instruction"),
        (b"0325000067800000", "unsupported_instruction"),
        (b"6301000067800000", "invalid_branch_target"),
        (b"6f00800067800000", "invalid_branch_target"),
    ],
)
def test_invalid_or_out_of_bounds_instructions(code, reason):
    with pytest.raises(cpu.CodeError, match=reason):
        cpu.decode(code)


def test_program_cannot_loop_or_fall_off_end():
    with pytest.raises(cpu.CodeError, match="instruction_budget"):
        cpu.step(cpu.decode(study.code("loop")), 100, 0)
    with pytest.raises(cpu.CodeError, match="fell_off_program"):
        cpu.step(cpu.decode(b"6f0080006780000013050000"), 100, 0)
    assert cpu.step(cpu.decode(b"1305f0ff67800000"), 100, 0)[0] == (1 << 32) - 1


def test_exact_inclusive_windows_and_attribution():
    assert behavior.classify((100, 5000), [(1100, 1), (7600, 0)]) == ([], 0)
    assert behavior.classify((), []) == ([], None)
    for targets, edges, why in [
        ([], [(200, 1)], "extra"),
        ([100], [], "missing"),
        ([100], [(1099, 1)], "early"),
        ([5000], [(7601, 1)], "late"),
    ]:
        issues, margin = behavior.classify(targets, edges)
        assert margin is None and issues[0]["reason"] == why
    assert behavior.adc(-1) == 0 and behavior.adc(1.65) == 512 and behavior.adc(5) == 1023
    with pytest.raises(ValueError):
        behavior.adc(float("nan"))


def test_development_archive_and_bad_waveform():
    summary = audit.check(ARCHIVE)
    assert summary["accepted"] and summary["control_ticks"] == 71680
    assert sum(t["samples"] for t in summary["frontends"].values()) == 17920
    assert summary["counts"]["pass"] == 2
    assert summary["counts"]["budget_exhausted"] == 1
    raw = json.loads((ARCHIVE / "samples.json").read_bytes())
    plan = study.plan()
    raw["waves"]["joint"]["ordinary"][0][0] = 1.25
    r = audit.summarize(plan, raw)
    assert not r["accepted"] and r["frontends"]["joint"]["adc_disagreements"] == 1
    raw["waves"]["alternate"]["reject_low"][0].pop()
    with pytest.raises(ValueError):
        audit.summarize(plan, raw)


def test_no_oracle_in_participant_directory_or_public_image(tmp_path):
    plain = tmp_path / "public"
    assert main(["firmware", "export", "W01", "--out", str(plain)]) == 0
    assert (plain / "firmware.hex").read_bytes() == study.code("constant")
    assert not any(json.loads((plain / "design.json").read_bytes()).values())
    assert "persistent" not in (plain / "instruction.md").read_text()
    dst = tmp_path / "task"
    assert main(["harbor", "firmware", "W01", "--out", str(dst)]) == 0
    assert not (dst / "solution").exists()
    assert json.loads((dst / "bundle.json").read_bytes())["artifacts"] == [
        "/work/design.json",
        "/work/firmware.hex",
    ]
    assert "copperloop firmware grade W01 /work --out" in (dst / "tests/test.sh").read_text()
    (plain / "firmware.hex").unlink()
    (plain / "firmware.hex").symlink_to(spec.ROOT / "persistent.hex")
    assert main(["firmware", "grade", "W01", str(plain), "--out", str(tmp_path / "bad")]) == 1
    assert (
        json.loads((tmp_path / "bad/grade.json").read_bytes())["reason"]
        == "missing_or_linked_program"
    )


def test_corrupt_waveform_header_or_grid_fails_closed(tmp_path):
    from copperloop.functional.spice import SimulatorError

    (tmp_path / "engine.log").write_text("nothing")
    file = tmp_path / "samples.tsv"
    file.write_text("time v(out2)\n0 0\n")
    with pytest.raises(SimulatorError, match="channels"):
        waveform.extract(tmp_path, {"v(out1)": None})
    file.write_text("time v(out1)\n0 0\n")
    with pytest.raises(SimulatorError, match="grid"):
        waveform.extract(tmp_path, {"v(out1)": None})
