import json
from pathlib import Path

import pytest

from copperloop.cli import arguments
from copperloop.eco.paired import stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def panel():
    return json.loads((DOC / "margin/summary.json").read_bytes())


def test_workers_match_serial_for_missing_evidence():
    data = panel()
    for case in data["cases"].values():
        case["rows"] = []
    for jobs in (1, 2):
        with pytest.raises(ValueError, match="Malformed paired solver archive"):
            stress.audit(data, jobs=jobs)


def test_manifest_order_and_worker_cap(monkeypatch):
    data = panel()
    keys = data["design"]["cases"][::-1]
    data["design"]["cases"] = keys
    expected = json.loads((DOC / "margin/statistics.json").read_bytes())
    log = []

    class Result:
        def __init__(self, key):
            self.key = key

        def result(self):
            log.append(self.key)
            return [g for g in expected["groups"] if g["case"] == self.key]

    class Pool:
        def __init__(self, max_workers):
            assert max_workers == len(keys)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def submit(self, func, key, case, protocol):
            assert func is stress.audit_board
            assert case is data["cases"][key] and protocol == data["protocol"]
            return Result(key)

    monkeypatch.setattr(stress, "ProcessPoolExecutor", Pool)
    stats = stress.audit(data, jobs=4)
    assert log == keys
    assert list(dict.fromkeys(g["case"] for g in stats["groups"])) == keys
    assert stats["totals"] == expected["totals"]


def test_worker_bound_and_serial_option():
    for cmd in ("referee", "consistency", "factorial"):
        assert arguments(["eco", cmd]).audit_jobs == 4
    for cmd in ("report", "replay"):
        assert arguments(["eco", cmd, "summary.json", "--audit-jobs", "1"]).audit_jobs == 1
    with pytest.raises(SystemExit):
        arguments(["eco", "report", "summary.json", "--audit-jobs", "5"])
    data = panel()
    for jobs in (0, True, 5):
        with pytest.raises(ValueError, match="worker count"):
            stress.audit(data, jobs=jobs)
