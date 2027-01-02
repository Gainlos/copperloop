"""Hardware and firmware never share a pass flag without checking the native response."""

import shutil

import pytest

from copperloop.firmware import audit, grade, study

pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli")),
    reason="requires native controller verification",
)


@pytest.fixture(scope="module")
def plan():
    return {(r["board"], r["controller"]): r for r in study.plan()["trials"]}


@pytest.mark.parametrize(
    ("hardware", "controller", "expected"),
    [
        ("joint", "persistent", "pass"),
        ("alternate", "hysteresis", "behavior_failure"),
        ("joint", "loop", "budget_exhausted"),
        ("blank", "constant", "hardware_failure"),
    ],
)
def test_native_controller_isolation_and_trace(plan, tmp_path, hardware, controller, expected):
    row = plan[hardware, controller]
    study.deliver(tmp_path / "input", row)
    result = grade.evaluate(tmp_path / "input", tmp_path / "evidence")
    assert result["status"] == expected
    record, waves = audit._intake(tmp_path, row)
    outcome, _ = audit._replay(row, record, waves)
    assert outcome["status"] == expected
    if expected in ("pass", "behavior_failure"):
        assert result["hardware"]["passed"] and bool(result["behavior"]["failed_episodes"]) == (
            expected == "behavior_failure"
        )
        assert not audit._compare(audit._task(row), waves)["adc_disagreements"]
        (tmp_path / "evidence/events.json").write_text("[]")
        with pytest.raises(ValueError, match="artifacts"):
            audit._intake(tmp_path, row)
