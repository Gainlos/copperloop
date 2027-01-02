"""All dispatch tests use T00 and local in-memory responses only."""

import asyncio
from pathlib import Path

import pytest

from copperloop.blind import kit
from copperloop.blind.workorder import DEV, canonical, parse
from copperloop.blind_study.admission import write
from copperloop.budget_study import diagnostic, probe, report, score, session, study

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v35"
LOCK = ARCHIVE.parent / "v33/lock.json"


def fixture():
    cfg = study.frozen(LOCK, ARCHIVE)
    return cfg | dict(products={p: kit.bundle_id(DEV) for p in cfg["products"]})


def reply(name, count):
    return 200, dict(
        stop_reason="tool_use",
        usage={"input_tokens": 123, "output_tokens": count},
        content=[dict(type="tool_use", name=name, input=probe.FIXTURE, id="T00")],
    )


def test_preregistration_and_latin_rotation():
    plan = study.frozen(LOCK, ARCHIVE)
    assert len(plan["order"]) == 72
    assert len({s["id"] for s in plan["order"]}) == 72
    for model in plan["models"]:
        for task in plan["products"]:
            lane = [s for s in plan["order"] if s["arm"] == model["model"] and s["product"] == task]
            assert len(lane) == 9
            for i in range(3):
                assert {s["cap"] for s in lane[i::3]} == set(probe.CAPS)
                assert {s["cap"] for s in lane if s["repeat"] == i + 1} == set(probe.CAPS)


def test_no_default_traffic(tmp_path):
    with pytest.raises(ValueError, match="live"):
        asyncio.run(probe.run(tmp_path, live=False))
    with pytest.raises(ValueError, match="live"):
        study.run(tmp_path, tmp_path, LOCK, ARCHIVE, live=False)


@pytest.mark.parametrize("cap", probe.CAPS)
def test_ceiling_is_cumulative(tmp_path, cap):
    requests = []

    async def send(cfg, payload, timeout):
        requests.append(payload["max_tokens"])
        if len(requests) == 1:
            return reply("preview_design", cap - 512)
        return reply("submit_design", 512)

    row = asyncio.run(session.play(DEV, {"model": "fixture"}, tmp_path, cap, request=send))
    assert requests == [cap, 512]
    assert row["status"] == "delivered"
    score.events(row | dict(cap=cap, submitted=study.driver.files(tmp_path / "delivery")))
    row["events"][1]["limit"] += 1
    with pytest.raises(ValueError, match="budget"):
        score.events(row | dict(cap=cap))


@pytest.mark.parametrize("mode", ["timeout", "length", "guard", "schema", "http"])
def test_budget_status_and_no_duplicate(tmp_path, mode):
    async def send(cfg, payload, timeout):
        if mode == "timeout":
            raise TimeoutError
        code, response = reply("preview_design", 100)
        if mode == "length":
            response["stop_reason"] = "max_tokens"
        if mode == "guard":
            response["usage"]["input_tokens"] = 250000
        if mode == "schema":
            response["content"][0]["input"] = {}
        if mode == "http":
            return 429, {}
        return code, response

    row = asyncio.run(session.play(DEV, {"model": "fixture"}, tmp_path, 80000, request=send))
    assert len(row["events"]) == 1 and not (tmp_path / "delivery").exists()
    assert row["status"] == {"schema": "invalid_submission", "http": "runtime_error"}.get(
        mode, "budget_exhausted"
    )
    score.events(row | dict(cap=80000))


def test_local_roster_and_tamper(tmp_path):
    cfg = fixture()
    tasks = {p: DEV for p in cfg["products"]}

    async def send(cfg, payload, timeout):
        assert len(payload["messages"]) in (1, 3)
        return reply("preview_design" if len(payload["messages"]) == 1 else "submit_design", 100)

    write(tmp_path / "plan.json", cfg)
    asyncio.run(study.batch(tmp_path, cfg, tasks, request=send))
    rows = score.closed(tmp_path, cfg, tasks)
    assert len(rows) == 72 and all(r["status"] == "delivered" for r in rows)
    path = tmp_path / "b01/preview-1.json"
    raw = path.read_bytes()
    path.write_bytes(canonical(parse(raw) | dict(result={})))
    with pytest.raises(ValueError, match="preview_drift"):
        score.closed(tmp_path, cfg, tasks)
    path.write_bytes(raw)
    (tmp_path / "b01/delivery/bom.csv").write_bytes(b"tamper")
    with pytest.raises(ValueError, match="delivery_drift"):
        score.closed(tmp_path, cfg, tasks)


def test_reservation_and_shared_stop(tmp_path):
    cfg = fixture()
    write(tmp_path / "plan.json", cfg)
    tasks = {p: DEV for p in cfg["products"]}
    (tmp_path / "b01").mkdir()
    calls = []

    async def send(cfg, payload, timeout):
        calls.append(1)
        return 429, {}

    asyncio.run(study.batch(tmp_path, cfg, tasks, request=send))
    rows = score.closed(tmp_path, cfg, tasks)
    assert rows[0]["reason"] == "interrupted" and len(calls) == 1
    assert sum(r["status"] == "unrun" for r in rows) == 70


def test_shunts_are_diagnostic_only():
    assert diagnostic.floating({"C1": ["VIN", "B"], "C2": ["B", "OUT"]}) == ["B"]
    assert diagnostic.floating({"C1": ["VIN", "B"], "R1": ["B", "OUT"]}) == []
    text = "test\nVvin_0_0 vin_0_0 0 0\nVvin_1_0 vin_1_0 0 0\n.control\n.endc\n.end\n"
    changed = diagnostic.stabilized(text, ["B"], 10**12)
    assert changed.count("Raudit") == 2 and "Raudit" not in text
    with pytest.raises(ValueError):
        diagnostic.stabilized(text, ["OUT"], 10**12)
    q = {"x": (0, "nominal", "diff", 1, 2, 1.0)}
    assert diagnostic.compare({"x": 0.9}, q)["crossings"] == 1
    with pytest.raises(ValueError):
        diagnostic.compare({"x": float("nan")}, q)
    with pytest.raises(ValueError):
        diagnostic.compare({}, q)


def test_historical_audit_does_not_change_scores():
    old = (ARCHIVE.parent / "v34/summary.json").read_bytes()
    info = parse((ARCHIVE / "legacy.json").read_bytes())
    report.check_diagnostics(info, old)
    assert [r["id"] for r in info["items"]] == ["s02", "s24"]
    for item in info["items"]:
        d = item["diagnostic"]
        assert d["dc_floating"] and d["singular"]
        assert len(d["checks"]) == 2
        assert all(m["clean"] and m["outside"] == m["crossings"] == 0 for m in d["checks"])
    info["scoring_effect"] = "pass"
    with pytest.raises(ValueError):
        report.check_diagnostics(info, old)


def test_release_offline_and_tamper(tmp_path):
    import shutil

    data = report.load(LOCK, ARCHIVE)
    assert len(data["groups"]) == 24 and len(data["pairs"]) == 24
    assert len(data["shared_controls"]) == 4
    assert sum(g["observed"] + g["unrun"] for g in data["totals"]) == 72
    assert sum(g["requests"] for g in data["totals"]) == sum(g["requests"] for g in data["usage"])
    out = tmp_path / "checked.html"
    report.render(data, out)
    assert "__DATA__" not in out.read_text() and "fetch(" not in out.read_text()
    with pytest.raises(FileExistsError):
        report.render(data, out)
    folder = tmp_path / "v35"
    shutil.copytree(ARCHIVE, folder)
    (tmp_path / "v34").mkdir()
    shutil.copy(ARCHIVE.parent / "v34/plan.json", tmp_path / "v34")
    (folder / "summary.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="archive_digest"):
        report.load(LOCK, folder)


@pytest.mark.parametrize(
    "part", ["budget", "request", "count", "verdict", "delta", "note", "reason"]
)
def test_receipt_structural_checks(part):
    data = parse((ARCHIVE / "summary.json").read_bytes())
    rows = data["trials"]
    row = next(r for r in rows if r["status"] == "pass")
    if part == "budget":
        row["cap"] += 1
    elif part == "request":
        row["events"][0]["limit"] += 1
    elif part == "count":
        rows.pop()
    elif part == "verdict":
        row["native"]["gates"]["drc"] = False
    elif part == "delta":
        data["pairs"][0]["wins"] += 1
    elif part == "note":
        row["events"][0]["content"] = "unexpected"
    elif part == "reason":
        row["reason"] = "timeout"
    with pytest.raises(ValueError):
        report.reconcile(data, study.frozen(LOCK, ARCHIVE))
