"""Validate raw, paired external rewards separately from the two native CAD checks."""

import json

from ..blind.workorder import canonical, digest
from ..revision import core
from ..transferlab.contract import need
from . import candidate, contract, delivery, readback

POLICY = "a14ffb4724d3749fb2ac9e3314a602faa50be514b04fa5fa14a38c067b3f8009"
RESULT = "05d587fc2814f65a0dc94d8360e2fa102c7922d1363e21987370451a1e66d63b"
TOOLS = ["9.0.8", "ngspice-44.2", "absent", "Python 3.13.5", "-1 38 65532"]
PHASES = {"producer", "handoff", "preflight", "verifier", "reward"}


def project(folder, policy):
    names = set(delivery.NAMES)
    need(folder.is_dir() and not folder.is_symlink(), "project_directory")
    index = {p.name: p for p in folder.iterdir()}
    need(names == index.keys(), "project_files")
    data = {}
    for f in policy["receipt"]["files"]:
        p = index[f["name"]]
        need(p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1, "project_file")
        with p.open("rb") as stream:
            raw = stream.read(f["size"] + 1)
        need(len(raw) == f["size"] and digest(raw) == f["sha256"], "project_hash")
        data[p.name] = raw
    packed, receipt = candidate._canonical(data)
    candidate.verified_files(packed, policy["receipt"]["binding_sha256"], expected=names)
    need(contract.pin(receipt) == contract.pin(policy["receipt"]), "project_receipt")
    return readback.audit(data)


def _assess(row, arm, policy):
    need(row["arm"] == arm and type(row["elapsed_ms"]) is int and row["elapsed_ms"] >= 0, "arm")
    fields = {"arm", "reward", "elapsed_ms", "status"}
    if row["status"] == "scored":
        fields |= {"hints", "pair"}
        hints = row["hints"]
        need(
            type(hints) is list
            and all(type(v) is str and len(v) <= 80 and v.isascii() for v in hints)
            and len(hints) <= 40,
            "hint",
        )
        packet = contract.reward(json.dumps(row["pair"]).encode(), ())
        need(contract.pin(row["reward"]) == contract.pin(packet["reward"]), "reward")
        phase = None
    else:
        fields.add("phase")
        phase = row["phase"]
        need(
            row["status"] in {"timeout", "unscored"} and row["reward"] is None and phase in PHASES,
            "unscored",
        )
    if arm == "independent":
        if phase in {None, "preflight", "verifier", "reward"}:
            fields.add("binding")
            need(row["binding"] == policy["receipt"]["binding_sha256"], "receipt")
        if phase in {None, "verifier", "reward"} or (phase == "preflight" and "checks" in row):
            fields.add("checks")
            if phase != "preflight":
                need(contract.pin(row["checks"]) == contract.pin(policy["checks"]), "native_checks")
    need(row.keys() == fields, "record_fields")


def summarize(batch, policy):
    try:
        return _summary(batch, policy)
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("batch_record") from exc


def _summary(batch, policy):
    need(
        batch.keys() == {"policy", "tools", "runs"}
        and batch["policy"] == POLICY
        and batch["tools"] == TOOLS,
        "probe",
    )
    a, b, c = rows = batch["runs"]
    for arm, row in zip(contract.ARMS, rows, strict=True):
        _assess(row, arm, policy)
    calibrated = a["reward"] == 0 and b["reward"] == 1
    score = c["reward"]
    return dict(
        calibrated=calibrated,
        example=score,
        valid=calibrated and score is not None,
        statuses=[x["status"] for x in rows],
        scores=[x["reward"] for x in rows],
        measured=sum(x["reward"] is not None for x in rows),
        elapsed_ms=sum(x["elapsed_ms"] for x in rows),
    )


def aggregate(records, policy):
    need(len(records) == policy["batches"], "batches")
    rows = [summarize(v, policy) for v in records]
    scores = [a["example"] for a in rows if a["valid"]]
    complete = len(scores) == len(rows)
    return dict(
        batches=rows,
        calibrations=sum(a["calibrated"] for a in rows),
        observed=sum(a["measured"] for a in rows),
        attempts=len(rows) * 3,
        complete=complete,
        repeat_agreement=complete and len(set(scores)) == 1,
        unique_designs=1,
        products=1,
        model_calls=0,
        blind_tasks=0,
    )


def load(folder):
    policy = contract.read(folder, POLICY)
    data = core._read_record(folder / "batches.json")
    need(contract.pin(data) == RESULT, "external_trials")
    report = aggregate(data["records"], policy)
    need(contract.pin(data["aggregate"]) == contract.pin(report), "aggregate")
    return policy, data


def compare(folder, policy, data):
    record = core._read_record(folder / "batch.json")
    expected = core._read_record(folder / "started.json")
    need(expected == dict(policy=POLICY, tools=TOOLS), "start")
    for arm, row in zip(contract.ARMS, record["runs"], strict=True):
        need((folder / (arm + ".json")).read_bytes() == canonical(row), "raw_arm")
    observed = summarize(record, policy)
    if "binding" in record["runs"][-1]:
        need(
            contract.pin(project(folder / "dock", policy)) == contract.pin(data["readback"]),
            "physical",
        )
    return dict(
        observed=observed,
        adopted=False,
        matches=[
            observed["scores"] == row["scores"] and observed["statuses"] == row["statuses"]
            for row in data["aggregate"]["batches"]
        ],
    )
