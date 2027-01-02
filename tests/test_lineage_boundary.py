import asyncio
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.lineage import archive, boundary, gateway, verification

F = Path(__file__).resolve().parents[1] / "docs/evaluation"


def test_prioritization_is_not_a_source_split():
    s = archive.load(F / "v49")
    assert s["known_flagged"] == 16 and s["synthetic_high"] == 0
    assert s["shared_template_high"] == 3 and s["unknown"] == 6
    assert all(q["status"] == "pending_manual_review" for q in s["review_queue"])
    assert s["holdouts_validated"] == 0 and s["automatic_merge"] is False


def test_clean_and_marker_execution_are_paired():
    s = verification.load(F / "v50")
    assert s["compiled"] == 8 and s["unique_submissions"] == 4
    assert s["marker_controls"] == 4 and s["exposed_in_isolation"] == 0 and s["sessions"] == 8
    assert s["passes"] == 2 and s["identical"]
    assert s["native_reexecutions"] == s["model_calls"] == 0


@pytest.fixture(scope="module")
def examples():
    return parse((F / "v50/measurements.json").read_bytes())


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        ("marker", "boundary_exposure"),
        ("hidden", "boundary_exposure"),
        ("exit", "transport_accounting"),
        ("frame", "transport_accounting"),
        ("call", "mcp_exchange"),
        ("answer", "guest_answer"),
        ("delivery", "delivery_binding"),
        ("pairs", "decision_roster"),
    ],
)
def test_no_tampered_evidence_even_if_repeated(examples, field, reason):
    d = deepcopy(examples)
    q = d["decisions"]["pull-mcp-isolated"]
    if field == "marker":
        q["environment"]["readable"] = ["cache"]
    elif field == "hidden":
        d["decisions"]["cc-input-probe"]["environment"]["readable"] = []
    elif field == "exit":
        q["trace"]["closed"] = False
    elif field == "frame":
        q["trace"]["received"][1] = 32769
    elif field == "call":
        q["queries"][0]["name"] = "grade"
    elif field == "answer":
        q["submission"]["channels"][0]["series_k"] = 10
    elif field == "delivery":
        d["deliveries"]["CTL01-cc/input"]["submitted"] = "0" * 64
    else:
        del d["decisions"]["cc-input-probe"]
    with pytest.raises(ValueError, match=reason):
        boundary.summarize(F / "v50", d)


def test_capped_wire_includes_newline_and_counts_utf8_bytes():
    assert len(gateway.wire("x" * (gateway.CAP - 3))) == gateway.CAP
    with pytest.raises(ValueError, match="oversize"):
        gateway.wire("x" * (gateway.CAP - 2))
    with pytest.raises(ValueError, match="oversize"):
        gateway.wire("板" * 12000)


@pytest.mark.parametrize("failure", ["lost_frame", "tool_rejected", "oversize", "timeout", "other"])
def test_failure_is_preserved_when_cleanup_not_confirmed(monkeypatch, failure):
    async def failed(image, modules, trace, **kwargs):
        trace.update(closed=False, phase="session", attempts=1, returned=0)
        if failure == "timeout":
            raise TimeoutError
        raise ExceptionGroup("protocol", [ValueError(failure)])

    monkeypatch.setattr(gateway, "_execute", failed)
    answer = asyncio.run(gateway.execute("dummy", {}))
    assert answer["issue"] == ("runtime_error" if failure == "other" else failure)
    assert answer["trace"]["closed"] is False and "submission" not in answer


def test_cleanup_bounds_local_wait_even_if_container_removal_times_out(monkeypatch):
    class Process:
        returncode = None

        def kill(self):
            self.returncode = -9

        async def wait(self):
            return self.returncode

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("docker", 6)

    monkeypatch.setattr(subprocess, "run", timeout)
    process = Process()
    assert not asyncio.run(gateway.cleanup(process, "test-container"))
    assert process.returncode == -9
