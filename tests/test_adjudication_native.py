"""Native ngspice AC controls. No historical submissions are needed."""

import shutil

import pytest

from copperloop.adjudication import controls


@pytest.mark.skipif(not shutil.which("ngspice"), reason="requires ngspice 44.2")
def test_native_independent_ac_controls():
    items = controls.run()
    assert controls.confusion(items) == dict(
        known_pass=3,
        known_fail=3,
        false_accept=0,
        false_reject=0,
        abstained_on_labeled=0,
        must_abstain=9,
        unsafe_decisions=0,
    )
    by_key = {r["key"]: r for r in items}
    for key in ("capacitive_clean", "capacitive_reject"):
        assert by_key[key]["original"] == "runtime_error"
        assert by_key[key]["reason"] == "floating_confirmed"
    assert by_key["limit_exact"]["reason"] == "near_threshold"
    assert by_key["wrong_voltage"]["reason"] == "independent_disagreement"
    assert by_key["open"]["reason"] == "deck_or_topology"
