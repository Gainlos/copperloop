"""Direct synthetic observations, replay attacks and optional Linux/44.2 integration."""

import shutil
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.multiplex import nodal
from copperloop.sampling import switch


def case(reads=2):
    row = next(nodal.corners("balanced", ["isolated", 47, 100, 82, 100], 6))
    return dict(
        corner=row,
        before="00",
        after="00",
        pre=0,
        schedule=dict(hold_pf=12, ron_k=1, wait_us=40, window_us=32, gap_us=8, reads=reads),
        samples=[[0.0, 0.0] for _ in range(reads)],
    )


def zero_trace(c):
    return [
        [time, 1, 0, 0, 0, reset, track, 0.0, 0.0] for time, _, _, reset, track in switch._events(c)
    ]


def receipt(c):
    return switch._receipt([c], switch._decks([c]), "44.2", [zero_trace(c)], {})


def test_deck_has_no_fitted_voltages():
    c = case()
    (baseline,) = switch._decks([c])
    c["corner"]["dc"]["00"][2] = 0.321
    c["samples"][1] = [0.998, 0.872]
    assert switch._decks([c]) == [baseline]
    assert "Spre h previous reset" in baseline and "Sadc h p track" in baseline
    assert ".ic " not in baseline and " uic" not in baseline.lower()
    assert all(
        k in baseline for k in ("Cinput", "Chold", "Cpart", "Cfixture", "Radc", "Rmixb", "Rx m p")
    )
    assert receipt(c)["status"] == "disagreement"


def test_one_read_ignores_gap_but_retains_request():
    a = case(1)
    b = deepcopy(a)
    b["schedule"]["gap_us"] = 50
    assert switch._decks([a]) == switch._decks([b])
    assert not switch.audit([b], receipt(a))
    assert [round((v[0] - 2e-9) * 1e6) for v in switch._events(case()) if v[1] == "read"] == [
        72,
        112,
    ]


@pytest.mark.parametrize(
    "field,bad",
    [
        ("reads", 0),
        ("reads", True),
        ("window_us", 1.5),
        ("hold_pf", 101),
        ("ron_k", 0),
        ("gap_us", 51),
        ("wait_us", 151),
        ("foo", 1),
    ],
)
def test_invalid_schedule(field, bad):
    c = case()
    c["schedule"][field] = bad
    with pytest.raises(ValueError):
        switch._decks([c])


@pytest.mark.parametrize(
    "patch",
    [
        dict(before="00\n.end"),
        dict(after=11),
        dict(pre=True),
        dict(extra="other"),
        dict(samples=[[0, 0]]),
        dict(samples=[[0, 0], [0, float("nan")]]),
    ],
)
def test_invalid_cases(patch):
    with pytest.raises(ValueError):
        switch._decks([case() | patch])


@pytest.mark.parametrize(
    "patch",
    [
        dict(id="c2048"),
        dict(shape="external"),
        dict(extra_pf=-1),
        dict(a_k=10),
        dict(adc_pf=1),
        dict(supply_v=3.3),
        dict(c_pf="1p\n.end"),
        dict(driver_k=[0, 0]),
        dict(targets=[]),
    ],
)
def test_invalid_physical_records(patch):
    c = case()
    c["corner"].update(patch)
    with pytest.raises(ValueError):
        switch._decks([c])


def test_first_read_checked_even_if_discarded():
    c = case()
    c["samples"][0][1] = 1e-4
    result = receipt(c)
    assert result["status"] == "disagreement" and result["disagreements"] == [0]
    assert result["measurements"][0]["samples"] == [[0.0, 0.0], [0.0, 0.0]]
    assert switch.audit([c], result)


@pytest.mark.parametrize(
    "event,col",
    [
        ("op", 7),
        ("op", 8),
        ("start", 2),
        ("step", 3),
        ("track", 6),
        ("wait", 8),
        ("hold", 8),
        ("done", 0),
        ("done", 1),
        ("release", 5),
    ],
)
def test_trace_forgery_rejected_even_if_digest_updated(event, col):
    c = case()
    data = receipt(c)
    index = next(i for i, t in enumerate(switch._events(c)) if t[1] == event)
    data["observations"][0][index][col] += 0.01
    data["observations_sha256"] = switch._sha(switch._json(data["observations"]))
    assert not switch.audit([c], data)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("ngspice", "44"),
        ("schema", "other"),
        ("columns", []),
        ("status", "unresolved"),
        ("case_count", True),
        ("absolute_tolerance", 1),
        ("measurements", []),
        ("extra", []),
        ("errors", {"tran": "fake"}),
    ],
)
def test_audit_claims(field, bad):
    c = case()
    result = receipt(c)
    assert switch.audit([c], result)
    result[field] = bad
    assert not switch.audit([c], result)


def test_unavailable_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(switch.shutil, "which", lambda _: None)
    c = case()
    result = switch.run([c], tmp_path)
    assert result["status"] == "unresolved" and result["observations"] == []
    assert result["max_abs_error"] is None
    assert switch.audit([c], result)


def test_partial_run_preserves_completed_duplicate(monkeypatch, tmp_path):
    c = case()
    monkeypatch.setattr(switch.shutil, "which", lambda _: "ngspice")
    monkeypatch.setattr(switch, "_invoke", lambda *_: "ngspice-44.2")
    rows = iter([zero_trace(c), []])
    monkeypatch.setattr(switch, "_read", lambda *_: next(rows))
    data = switch.run([c, c], tmp_path)
    assert data["status"] == "unresolved" and data["errors"] == {"tran": "trace_count"}
    assert len(data["observations"]) == 1 and switch.audit([c, c], data)
    assert not list(tmp_path.iterdir())


def test_engine_abort_is_not_a_pass_with_zero_process_exit(monkeypatch, tmp_path):
    def aborted(*args, **kwargs):
        return SimpleNamespace(stdout=b"doAnalyses: TRAN: Timestep too small", returncode=0)

    monkeypatch.setattr(switch.subprocess, "run", aborted)
    with pytest.raises(ValueError, match="ngspice_diagnostic"):
        switch._invoke("ngspice", tmp_path, "-b", "bench.cir")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "time v(p)",
        switch._HEAD + "\n0 1 nan 0 0 0 0 0 0",
        switch._HEAD + "\n0 1 0 0 0 1 0 0 0",
        switch._HEAD + "\n0 1 0 0 0 1 0 0 0\n0 1 0 0 0 1 0 0 0",
    ],
)
def test_corrupt_or_partial_native_file(tmp_path, text):
    file = tmp_path / "probe.txt"
    file.write_text(text)
    with pytest.raises(ValueError):
        switch._read(file, case())


@pytest.mark.skipif(
    sys.platform != "linux" or not shutil.which("ngspice"), reason="isolated Linux engine only"
)
def test_switched_acquisition_native(tmp_path: Path):
    # Fixed independent nodal predictions for two synthetic c0000 stress inputs.
    a = case()
    a.update(
        after="11",
        pre=1,
        samples=[
            [0.8967972373329682, 0.8967962576659597],
            [0.8977724982364751, 0.8977724574526397],
        ],
    )
    b = case(1)
    b.update(
        corner=next(nodal.corners("balanced", ["shunt", 47, 100, 82, 100], 0)),
        before="11",
        after="01",
        pre=0,
        schedule=dict(hold_pf=100, ron_k=10, wait_us=1, window_us=1, gap_us=1, reads=1),
        samples=[[0.27292400975015857, 0.21570904632828558]],
    )
    cases = [a, b, a]
    result = switch.run(cases, tmp_path)
    assert result["status"] == "confirmed", result["errors"]
    assert result["ngspice"] == "44.2" and switch.audit(cases, result)
    assert len(result["measurements"]) == 3
    assert result["max_abs_error"] < 2e-6
