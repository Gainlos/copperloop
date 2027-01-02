import json
from copy import deepcopy
from pathlib import Path
from uuid import UUID

import pytest

from copperloop.cli import main
from copperloop.comparison import archive, intake, plan
from copperloop.suite import registry

DOC = Path(__file__).resolve().parents[1] / "docs/evaluation/v24"
DATA = DOC / "paired"


def schedule():
    cohort = registry.selected("receivers")
    tags = {k: "sha256:" + r["transport_sha256"] for k, r in cohort.items()}
    return plan.manifest(plan.read(DOC / "actors.json"), "lab:v1", 3, tags, "2026-10-10T06:00:00Z")


def test_complete_archive():
    assert main(["experiment", "check", str(DATA)]) == 0
    result = archive.check(DATA)
    assert result["planned"] == result["observed"] == 24
    assert result["k"] == 3 and len(result["paired_projects"]) == 4
    assert result["model_arms"] == result["disagreements"] == 0
    assert result["arms"]["nominal"]["passed"] == 9
    assert result["arms"]["envelope"]["passed"] == 12
    assert result["delta"]["envelope"]["projects"]["receivers-n03"]["pass@1"] == 1
    assert result["delta"]["envelope"]["macro"]["pass^k"] == 0.25
    for arm in result["arms"].values():
        assert arm["probes"] == 3444
        assert arm["usage"]["n_input_tokens"] == {"observed": 0, "total": None}
        assert arm["distinct_artifacts"] == 4


def test_empty_study_is_not_zero_success(tmp_path):
    p = schedule()
    rows = intake.jobs(p, tmp_path)
    r = archive.summarize(p, rows)
    assert r["observed"] == 0
    assert not r["paired_projects"]
    assert r["delta"]["envelope"]["macro"]["pass@k"] is None
    for arm in r["arms"].values():
        assert arm["missing"] == 12 and arm["graded"] == arm["failed_tasks"] == 0
        assert arm["lower"]["pass@1"] == 0 and arm["upper"]["pass@1"] == 1
        assert arm["paired"]["pass@1"] is None
    (tmp_path / "unexpected").mkdir()
    with pytest.raises(ValueError, match="Unplanned"):
        intake.jobs(p, tmp_path)


def test_budget_error_excludes_the_entire_board():
    p = plan.read(DATA / "plan.json")
    rows = plan.read(DATA / "records.json")
    for r, error, status in (
        (rows[0], "AgentTimeoutError", "budget_exhausted"),
        (rows[1], "VerifierTimeoutError", "runtime_error"),
    ):
        for key in ("choices", "grade_sha256", "submission_sha256", "saved_sha256", "values"):
            del r[key]
        r.update(error=error, status=status)
        r["usage"]["n_output_tokens"] = 4
        r["usage"]["cost_usd"] = 0.0
    result = archive.summarize(p, rows)
    assert len(result["paired_projects"]) == 2
    a = result["arms"]["nominal"]
    assert a["runtime_errors"] == a["budget_exhausted"] == 1
    assert a["failed_tasks"] == 2 and a["graded"] == 10
    assert a["paired"]["pass@1"] == 1
    assert a["usage"]["cost_usd"] == {"observed": 2, "total": 0}
    assert a["usage"]["n_output_tokens"] == {"observed": 2, "total": 8}
    assert a["lower"]["pass@1"] == pytest.approx(8 / 12)
    assert a["upper"]["pass@1"] == pytest.approx(10 / 12)
    assert result["delta"]["envelope"]["macro"]["pass@1"] == 0


def test_at_least_once_and_always_differ():
    rows = [dict(status=s, observed=None) for s in ("pass", "invalid_artifact", "pass")]
    assert archive.cell(rows)["rates"] == {"pass@1": 2 / 3, "pass@k": 1, "pass^k": 0}
    rows[-1]["status"] = "missing"
    bounded = archive.cell(rows)
    assert bounded["rates"] is None
    assert bounded["lower"] == {"pass@1": 1 / 3, "pass@k": 1, "pass^k": 0}
    assert bounded["upper"] == {"pass@1": 2 / 3, "pass@k": 1, "pass^k": 0}


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "grade",
        "checksum",
        "ordering",
        "budget",
        "edited",
        "invalid",
        "secret",
        "negative",
        "mislabeled",
        "repeat",
    ],
)
def test_reject_changed_records(field):
    p = plan.read(DATA / "plan.json")
    rows = plan.read(DATA / "records.json")
    r = rows[0]
    if field == "id":
        r["trial_id"] = rows[1]["trial_id"]
    elif field == "grade":
        r["status"] = "electrical_failure"
    elif field == "checksum":
        r["task_checksum"] = "a" * 64
    elif field == "budget":
        p["limits"]["timeout_sec"] += 1
    elif field == "ordering":
        rows.reverse()
    elif field == "edited":
        r["values"][0] = 1e6
    elif field == "invalid":
        r["usage"]["cost_usd"] = True
    elif field == "secret":
        r["usage"]["extra"] = 123
    elif field == "negative":
        r["usage"]["n_input_tokens"] = -1
    elif field == "mislabeled":
        r.update(status="budget_exhausted", error="VerifierTimeoutError")
    else:
        rows.extend(rows[:1])
    with pytest.raises(ValueError):
        archive.summarize(p, rows)


def model():
    return dict(
        name="example",
        version="1.2.0",
        agent="lab.agents:Example",
        kind="model",
        provider="custom",
        model="org/model.2",
        api_protocol="example-json",
        reasoning_effort="high",
    )


def test_model_ids_and_limits():
    p = schedule()
    p["actors"]["envelope"] = model()
    plan.locked(p)
    a = model()
    cfg = dict(
        name=a["agent"],
        model_name="custom/org/model.2",
        kwargs=dict(api_protocol="example-json", reasoning_effort="high"),
    )
    intake.verify_actor(cfg, a)
    for override in [
        dict(model_name="custom/model.2"),
        dict(kwargs={}),
        dict(override_timeout_sec=400),
        dict(load_trajectory="x"),
    ]:
        with pytest.raises(ValueError):
            intake.verify_actor(cfg | override, a)
    for bad in [
        dict(api_protocol=None),
        dict(extra_field=1),
        dict(provider="custom/part"),
        dict(reasoning_effort=""),
        dict(agent="oracle"),
    ]:
        with pytest.raises(ValueError):
            plan.participants(p["actors"] | dict(envelope=a | bad))
    with pytest.raises(ValueError):
        plan.participants({"../extra": a, "valid": p["actors"]["nominal"]})


def test_duplicate_json_key(tmp_path):
    path = tmp_path / "plan.json"
    path.write_text('{"first":1,"first":2}')
    with pytest.raises(ValueError, match="Duplicate"):
        plan.read(path)


def raw_lock(p, task):
    return dict(
        task=dict(name=task, digest=p["task_digests"][task], type="local"),
        agent=dict(name="participants.actors:Nominal", kwargs={}),
        verifier=dict(disable=False, environment_mode="separate"),
        environment=dict(
            type="docker", delete=True, kwargs={}, extra_docker_compose=[], extra_allowed_hosts=[]
        ),
        timeout_multiplier=1,
    )


def test_read_trial_timeout_and_mismatched_identity(tmp_path):
    p = schedule()
    target = tmp_path / "nominal/1/job"
    folder = target / "first"
    folder.mkdir(parents=True)
    trials = [raw_lock(p, k) for k in p["task_digests"]]
    job = dict(
        harbor=dict(version="0.32.0", is_editable=False),
        retry={"max_retries": 0},
        n_concurrent_trials=1,
        trials=trials,
        created_at=p["created_at"],
    )
    trial = trials[0]
    actor = p["actors"]["nominal"]
    row = dict(
        id=str(UUID(int=1)),
        task_checksum="0" * 64,
        trial_name="first",
        config=trial,
        task_name="copperloop/receivers-n01",
        agent_execution=None,
        agent_result=None,
        started_at=p["created_at"],
        finished_at=p["created_at"],
        agent_info=dict(name=actor["name"], version=actor["version"], model_info=None),
        exception_info=dict(exception_type="AgentTimeoutError"),
        verifier_environment_mode="separate",
        reward_valid=False,
    )
    (target / "lock.json").write_text(json.dumps(job))
    (folder / "lock.json").write_text(json.dumps(trial))
    (folder / "result.json").write_text(json.dumps(row))
    observed = intake.jobs(p, tmp_path)
    assert archive.summarize(p, observed)["arms"]["nominal"]["budget_exhausted"] == 1
    for override in (
        dict(verifier_environment_mode="shared"),
        dict(agent_info={}),
        dict(id="wrong", task_name="copperloop/receivers-n03"),
    ):
        (folder / "result.json").write_text(json.dumps(row | override))
        with pytest.raises(ValueError):
            intake.jobs(p, tmp_path)
    (folder / "result.json").write_text(json.dumps(row))
    extra = deepcopy(job)
    extra["trials"][1]["environment"]["override_memory_mb"] = 1
    for changed in (extra, job | dict(retry={"max_retries": 1}), job | dict(n_concurrent_trials=2)):
        (target / "lock.json").write_text(json.dumps(changed))
        with pytest.raises(ValueError):
            intake.jobs(p, tmp_path)
