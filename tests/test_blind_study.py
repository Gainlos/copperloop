"""Offline formal-protocol boundary. Never open actual blind products or send requests."""

import asyncio
from pathlib import Path

import pytest

from copperloop.blind import baselines, kit
from copperloop.blind.workorder import DEV, canonical, parse
from copperloop.blind_study import admission, driver, protocol, report, session, verify

DOC = Path(__file__).resolve().parents[1] / "docs/evaluation"
LOCK = DOC / "v33/lock.json"
STUDY = DOC / "v34"


def test_locked_schedule_and_probe():
    plan = protocol.contract(LOCK)
    assert canonical(plan) == (STUDY / "plan.json").read_bytes()
    entries = plan["order"]
    assert len(entries) == 36
    assert {tuple(r[k] for k in ("arm", "product", "repeat")) for r in entries} == {
        (a, p, i)
        for a in (*protocol.MODELS, *protocol.BASELINES)
        for p in ("H01", "H02")
        for i in (1, 2, 3)
    }
    assert all(entries[i]["arm"] != entries[i + 1]["arm"] for i in range(0, 36, 2))
    receipt = parse((STUDY / "admission.json").read_bytes())
    cost = report.calibration(STUDY, plan, receipt)
    assert cost["requests"] == 20 and cost["unreported"] == 4
    assert cost["input_tokens"] + cost["output_tokens"] == 23658
    assert driver.runner_lock(STUDY / "plan.json", receipt) == parse(
        (STUDY / "registration.json").read_bytes()
    )
    for k in (1, 2):
        old = STUDY / f"preflight-{k}"
        original = parse((old / "plan.json").read_bytes())
        for name in ("models", "products", "order", "tools", "budget", "repeats", "stops"):
            assert original[name] == plan[name]
        assert not parse((old / "receipt.json").read_bytes())["passed"]


def test_opt_in_required(tmp_path):
    with pytest.raises(ValueError, match="live"):
        asyncio.run(admission.probe(tmp_path, LOCK, tmp_path, live=False))
    with pytest.raises(ValueError, match="live"):
        driver.run(tmp_path, LOCK, tmp_path, live=False)
    with pytest.raises(ValueError, match="live"):
        driver.open_cohort(tmp_path, LOCK, tmp_path, tmp_path, tmp_path, tmp_path, live=False)
    assert not list(tmp_path.iterdir())


def reply(action="submit_design", cost=200, finish="tool_use"):
    call = dict(type="tool_use", id="fixture", name=action, input=baselines.choose(DEV, "fixed"))
    return dict(
        content=[{"type": "text", "text": "private-test-message"}, call],
        usage={"input_tokens": 500, "output_tokens": cost},
        stop_reason=finish,
    )


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        ("bad_tool", "invalid_submission"),
        ("two", "invalid_submission"),
        ("no_usage", "runtime_error"),
        ("429", "runtime_error"),
        ("length", "budget_exhausted"),
        ("quota", "budget_exhausted"),
        ("timeout", "budget_exhausted"),
    ],
)
def test_charged_failure_accounting(tmp_path, kind, status):
    async def send(cfg, payload, timeout):
        data = reply()
        if kind == "bad_tool":
            data = reply("read_file")
        elif kind == "two":
            data["content"].append(data["content"][1])
        elif kind == "no_usage":
            data.pop("usage")
        elif kind == "429":
            return 429, {}
        elif kind == "length":
            data = reply(cost=20000, finish="max_tokens")
        elif kind == "quota":
            data = reply("preview_design", cost=20000)
        elif kind == "timeout":
            raise TimeoutError
        return 200, data

    row = asyncio.run(session.play(DEV, protocol.configs()[0], tmp_path, request=send))
    assert row["status"] == status and len(row["events"]) == 1
    if kind in ("quota", "length"):
        assert row["output_tokens"] == 20000
    assert not (tmp_path / "delivery").exists()
    assert "private-test-message" not in str(row)
    verify.validate_events(row | {"arm": protocol.MODELS[0]})


def test_proposal_isolation_charged_calls_and_tamper(tmp_path):
    cfg = protocol.contract(LOCK)
    cfg["products"] = {k: kit.bundle_id(DEV) for k in cfg["products"]}
    tasks = {k: DEV for k in cfg["products"]}
    requests = []

    async def send(config, payload, timeout):
        first = len(payload["messages"]) == 1
        assert payload["max_tokens"] == (20000 if first else 19800)
        assert [t["name"] for t in payload["tools"]] == ["preview_design", "submit_design"]
        assert not any(
            p in payload["messages"][0]["content"] for p in ("H01", "H02", "witness", "first.json")
        )
        requests.append(first)
        return 200, reply("preview_design" if first else "submit_design")

    (tmp_path / "sessions").mkdir()
    rows = asyncio.run(driver.batch(tmp_path, tasks, cfg, request=send))
    assert all(r["status"] == "delivered" for r in rows)
    assert len(requests) == 48 and requests.count(True) == 24
    assert verify.closed(tmp_path, tasks, cfg) == rows
    assert "private-test-message" not in (tmp_path / "sessions/s01/trial.json").read_text()
    preview = tmp_path / "sessions/s01/preview-1.json"
    raw = preview.read_bytes()
    data = parse(raw)
    data["result"]["purchase"]["lot"] = 999
    preview.write_bytes(canonical(data))
    with pytest.raises(ValueError, match="preview_drift"):
        verify.closed(tmp_path, tasks, cfg)
    preview.write_bytes(raw)
    (tmp_path / "sessions/s01/delivery/bom.csv").write_bytes(b"forged")
    with pytest.raises(ValueError, match="changed_submission"):
        verify.closed(tmp_path, tasks, cfg)


def test_stops_and_reservations(tmp_path):
    row = protocol.schedule()[0]
    folder = tmp_path / "sessions" / row["id"]
    folder.mkdir(parents=True)
    prior = asyncio.run(driver.trial(tmp_path, row, DEV, {}, None, None))
    assert prior["reason"] == "interrupted"
    assert asyncio.run(driver.trial(tmp_path, row, DEV, {}, None, None)) == prior
    assert driver.stopped([prior, prior], row["arm"]) == "consecutive_runtime_errors"
    assert not driver.stopped([prior, prior], protocol.MODELS[-1])
    assert (
        driver.stopped([prior | {"events": [{"http": 429}]}], protocol.MODELS[-1]) == "shared_http"
    )
    assert (
        driver.stopped([prior, prior | {"status": "budget_exhausted"}, prior], row["arm"]) is None
    )


def test_unmeasured_never_electrical_failure():
    gates = dict(
        erc=True,
        drc=False,
        parity=True,
        agreement=True,
        geometry=True,
        mechanical=True,
        topology=True,
        procurement=True,
        behavior=None,
    )
    native = dict(
        status="physical_failure",
        gates=gates,
        observations=0,
        outside=0,
        quality={"worst_margin": None},
        saved="s",
        engines={"kicad": "10.0.8", "ngspice": "44.2"},
        physical_counts=dict(drc={}, erc={}, parity={}, opens=1),
    )
    assert report.native_status(native) == "physical_failure"
    gates["behavior"] = False
    with pytest.raises(ValueError, match="unmeasured"):
        report.native_status(native)


def test_public_release_and_isolated_viewer(tmp_path):
    data = report.load(STUDY, LOCK)
    summary = report.overview(data)
    assert summary["planned"] == 24
    assert len(data["groups"]) == 12
    comparisons = list(report.pairs(data["trials"]))
    assert len(comparisons) == 30
    assert all(p["wins"] + p["ties"] + p["losses"] == p["n"] for p in comparisons)
    assert all((p["n"] < 3) == (p["delta"] is None) for p in comparisons)
    assert all(
        "design" not in e and "content" not in e and "input" not in e
        for row in data["trials"]
        for e in row["events"]
    )
    out = tmp_path / "study.html"
    report.render(data, out)
    html = out.read_text(encoding="utf8")
    assert "__DATA__" not in html and "H01" in html and "H02" in html
    assert "<script src" not in html and "fetch(" not in html
    with pytest.raises(FileExistsError):
        report.render(data, out)


@pytest.mark.parametrize("where", ["stats", "slot", "gates", "closure", "usage", "repeat"])
def test_structural_reaudit_detects_inconsistent_records(where):
    data = parse((STUDY / "summary.json").read_bytes())
    rows = data["trials"]
    if where == "stats":
        data["groups"][0]["passed"] += 1
    elif where == "slot":
        rows[0]["product"] = rows[1]["product"]
    elif where == "gates":
        row = next(r for r in rows if r["native"] and r["native"].get("gates"))
        gates = row["native"]["gates"]
        gates["drc"] = not gates["drc"]
    elif where == "closure":
        rows[0]["elapsed_s"] += 1
    elif where == "usage":
        row = next(r for r in rows if r["events"])
        row["events"][0]["limit"] += 1
    else:
        rows.pop()
    with pytest.raises(ValueError):
        report.audit(
            data,
            parse((STUDY / "plan.json").read_bytes()),
            parse((STUDY / "registration.json").read_bytes()),
        )


def test_public_digest_cannot_be_skipped(tmp_path):
    import shutil

    folder = tmp_path / "archive"
    shutil.copytree(STUDY, folder)
    with (folder / "summary.json").open("ab") as output:
        output.write(b" ")
    with pytest.raises(ValueError, match="archive_digest"):
        report.load(folder, LOCK)
    (folder / "results.lock").unlink()
    with pytest.raises(FileNotFoundError):
        report.load(folder, LOCK)
