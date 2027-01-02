"""Offline, semantic audit of the frozen PCBA-Bench Docker calibration.

No access to archives, runners, model clients or credentials. Artifact identifiers
bind observations across roles. Authentication of the six original files belongs
to a separate outer lock. This module cannot authenticate a coherent forgery.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
from copy import deepcopy
from pathlib import Path

FILES = (
    "inventory.json",
    "first-three.json",
    "additional-seven.json",
    "diagnostics.json",
    "ht-fer-setup.json",
    "runtime.json",
)
_INVENTORY, _FIRST, _MORE, _DIAG, _SETUP, _PROBE = FILES
_VP = "vp-aux-v0.1-design"
_AC = "ac-mx-v1-design"
_SF = "sf-spk-v1.0.1-design"
_DOCK = "rf-dock-v0.1-design"
_HUB = "dw-hub-v2.0-upgrade"
_KTL = "ht-ktl-v2.0-upgrade"
_PF = "pf-desk-v2.0-upgrade"
_TAB = "rf-tab-v0.9-change"
_FER = "ht-fer-v0.2-change"
_LW = "lw-dim-v1-change-b"
_BATCHES = {
    _FIRST: (_FER, _HUB, _AC),
    _MORE: (_PF, _TAB, _SF, _VP, _DOCK, _LW, _KTL),
    _DIAG: (_FER, _PF, _TAB, _AC),
    _SETUP: (_FER,),
}
_USER = "65532:65532"
_RUNTIME = dict(
    mode="docker-final-stage", platform="linux/amd64", runtime_user=_USER, docker_engine="29.5.3"
)
_RELEASE = dict(
    dataset="hhhhhhejia/PCBA-Bench",
    revision="fbccbf2c5963aa622b4497722a574a8c49b25cec",
    manifest_sha256="e73a81cfcd8bee09354e2980db0b8ca952dfb18c8112f9aa5e64cac28a5bcbb1",
)
_BASE = "ghcr.io/xiaomaotou147/"
_AIR = (
    _BASE
    + "dw-air-toolchain@sha256:1445cef19b926fc815aedfa6611461cb812a33f371a4feba9b23dc1d778a4859"
)
_AIR2 = (
    _BASE
    + "dw-air-toolchain@sha256:b6a10f22a60d6458e8ae1635dc8406468df75e7446f7efcbc073c64d9aa7883e"
)
_RF = (
    _BASE
    + "rf-dock-toolchain@sha256:efaf83b9d0fc8dd953f883db7803a6beaf66ed462fc1b4ce1d65507404bfe485"
)
# The published inventory order differs from execution order. Preserve both.
# Fields: category, base, agent/verifier identities and three independent time caps.
_SPECS = {
    _VP: ("design", _RF, "solver", "root", 10800, 5400, 180),
    _AC: ("design", _AIR, _USER, _USER, 10800, 1800, 600),
    _SF: ("design", _RF, _USER, "root", 7200, 1800, 600),
    _DOCK: ("design", _RF, "designer", "root", 21600, 14400, 600),
    _HUB: ("upgrade", _AIR2, _USER, "root", 10800, 1800, 180),
    _KTL: ("upgrade", _AIR, _USER, "root", 10800, 1800, 180),
    _PF: ("upgrade", _AIR, "solver", "65532", 10800, 1800, 360),
    _TAB: ("change", _AIR, "solver", "root", 7200, 5400, 600),
    _FER: ("change", _AIR, _USER, _USER, 1800, 1800, 600),
    _LW: ("change", _AIR, _USER, _USER, 7200, 1800, 600),
}
_POLICY_MARKERS = [
    "build policy could not be installed",
    "function not implemented",
    "valueerror",
    "traceback",
]
_LANDLOCK = dict(runtime_uid=65532, landlock_abi=None, landlock_errno=38)
_LIMIT = 65536


def _need(value, code):
    if not value:
        raise ValueError(code)


def _keys(row, fields, code):
    _need(type(row) is dict and row.keys() == set(fields), code)


def _same(actual, expected):
    """Compare the JSON types too. In Python True == 1 and False == 0."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return actual.keys() == expected.keys() and all(
            _same(actual[k], v) for k, v in expected.items()
        )
    if type(expected) is list:
        return len(actual) == len(expected) and all(
            _same(actual[i], v) for i, v in enumerate(expected)
        )
    return actual == expected


def _finite(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:
        return False


def _id(value, prefix=""):
    _need(type(value) is str and re.fullmatch(prefix + "[0-9a-f]{64}", value), "identifier")


def _contract(task, source):
    category, base, agent, verifier, agent_secs, verifier_secs, build_secs = _SPECS[task]
    _need(type(source) is dict, "contract")
    _id(source.get("dockerfile_sha256"))
    stages = ["schematic", "layout", "integration"] if category == "upgrade" else []
    if task == _PF:
        stages.insert(2, "firmware")
    markers = ["prctl", "seccomp"] if task in (_FER, _KTL, _LW) else []
    if task == _FER:
        markers.insert(0, "landlock")
    expected = dict(
        schema="1.4",
        platform=_RUNTIME["platform"],
        sandbox_markers=markers,
        storage_mb=2048 if task == _VP else 4096,
        base=base,
        dockerfile_sha256=source["dockerfile_sha256"],
        steps=stages,
        network="no-network",
        agent_user=agent,
        verifier_user=verifier,
        verifier_mode="separate",
        artifacts=["/app/output" if task == _DOCK else "/app/submission"],
        cpus=2,
        memory_mb=3968 if task in (_HUB, _KTL) else 4096,
        agent_seconds=agent_secs,
        verifier_seconds=verifier_secs,
        build_seconds=build_secs,
    )
    _need(_same(source, expected), "contract")


def _inventory(frame):
    _keys(frame, (*_RELEASE, "archives"), "inventory")
    _need(all(frame[k] == v for k, v in _RELEASE.items()), "release")
    rows = frame["archives"]
    _need(type(rows) is list and len(rows) == len(_SPECS), "archive_count")
    manifest = ["file,bytes,sha256\r\n"]
    result = {}
    for i, task in enumerate(_SPECS):
        row = rows[i]
        _keys(row, ("file", "sha256", "members", "bytes", "contract"), "archive")
        _need(row["file"] == f"tasks/{task}.zip", "archive_identity")
        _need(
            all(type(row[k]) is int and 0 < row[k] < 2**31 for k in ("members", "bytes")),
            "archive_size",
        )
        _id(row["sha256"])
        _contract(task, row["contract"])
        manifest.append(f"{row['file']},{row['bytes']},{row['sha256']}\r\n")
        result[task] = row
    # This is the publisher's ZIP manifest, not a digest of a local report.
    _need(
        hashlib.sha256("".join(manifest).encode("ascii")).hexdigest() == frame["manifest_sha256"],
        "manifest",
    )
    _need(sum(row["members"] for row in rows) == 940, "member_count")
    _need(
        len({row["contract"]["dockerfile_sha256"] for row in rows}) == len(rows), "dockerfile_alias"
    )
    return result


def _event(source, task, arm):
    """Only these redacted observations belong to the historical role and arm."""
    if task == _KTL:
        return dict(
            error="docker run exited 1 (unknown)",
            diagnostic="verifier_requires_uid_zero",
            phase="verifier",
        )
    if task == _TAB:
        message = "failed to map segment" if source == _DIAG else "traceback"
        return dict(error=f"docker run exited 1 ({message})", phase="verifier")
    if arm == "noop":
        return {}
    if source == _SETUP:
        return dict(error="docker run exited 1 (read-only file system)")
    if source == _DIAG and task in (_FER, _PF):
        return dict(diagnostic_markers=_POLICY_MARKERS if task == _FER else ["no parseable native"])
    if source == _FIRST and task == _AC:
        return dict(error="docker run exited 1 (unknown)")
    if task in (_LW, _AC):
        return dict(error="docker run exited 1 (infrastructure_error)", phase="verifier")
    if task == _SF:
        return dict(error="docker run exited 1 (timeout)", phase="verifier")
    return {}


def _arms(source, task, rows):
    _need(type(rows) is list and len(rows) == 2, "arms")
    found = {}
    for expected, arm in enumerate(("noop", "reference")):
        run = rows[expected]
        event = _event(source, task, arm)
        _keys(run, ("arm", "expected", "reward", "matched", "seconds", *event), "run_fields")
        _need(run["arm"] == arm and _same(run["expected"], expected), "arm_identity")
        _need(all(_same(run[k], v) for k, v in event.items()), "event_scope")
        reward = run["reward"]
        _need((reward is None) == ("error" in event), "error_reward")
        _need(reward is None or (_finite(reward) and 0 <= reward <= 1), "reward")
        _need(run["matched"] is (reward == expected), "matched")
        _need(_finite(run["seconds"]) and run["seconds"] > 0, "duration")
        if "diagnostic_markers" in event:
            _need(0 < reward < 1, "marker_without_partial_score")
        found[arm] = deepcopy(run)
    return found


def _batch(frame, source, archives):
    header = {**_RELEASE, **_RUNTIME}
    if source == _DIAG:
        header["purpose"] = "diagnostic-only"
    _keys(frame, (*header, "results"), "batch")
    _need(all(_same(frame[k], v) for k, v in header.items()), "batch_context")
    rows = frame["results"]
    tasks = _BATCHES[source]
    _need(type(rows) is list and len(rows) == len(tasks), "batch_count")
    telemetry = _LANDLOCK if source in (_MORE, _DIAG) else {}
    output = {}
    for i, task in enumerate(tasks):
        row = rows[i]
        _keys(
            row,
            ("task", "zip_sha256", "base", "context_sha256", "image", "tools", "runs", *telemetry),
            "record",
        )
        _need(row["task"] == task, "batch_order")
        contract = archives[task]["contract"]
        _need(
            row["zip_sha256"] == archives[task]["sha256"] and row["base"] == contract["base"],
            "provenance",
        )
        _id(row["image"], "sha256:")
        _id(row["context_sha256"])
        tools = {
            "kicad-cli": "9.0.8",
            "ngspice": "ngspice-44.2",
            "python": "Python 3.13.5",
            "arm-none-eabi-gcc": "absent" if contract["base"] == _RF else "14.2.1",
        }
        _need(_same(row["tools"], tools), "tools")
        _need(all(_same(row[k], v) for k, v in telemetry.items()), "telemetry")
        output[task] = (
            _arms(source, task, row["runs"]),
            deepcopy({k: v for k, v in row.items() if k not in ("task", "runs", *telemetry)}),
        )
    return output


def _runtime(probe, ac):
    _keys(probe, ("mode", "task", "image", "docker", "inside"), "probe")
    _need(
        probe["mode"] == "read-only-probe"
        and probe["task"] == _AC
        and probe["image"] == ac["environment"]["image"],
        "probe_binding",
    )
    contract = ac["contract"]
    memory = contract["memory_mb"] * 1024**2
    expected = dict(
        NetworkMode="none",
        ReadonlyRootfs=True,
        Privileged=False,
        CapDrop=["ALL"],
        SecurityOpt=["no-new-privileges:true"],
        PidsLimit=256,
        NanoCpus=contract["cpus"] * 10**9,
        Memory=memory,
        MemorySwap=memory,
    )
    _need(_same(probe["docker"], expected), "probe_isolation")
    inside = dict(
        kernel="6.12.76-linuxkit",
        architecture="x86_64",
        uid=65532,
        gid=65532,
        landlock_abi=None,
        landlock_errno=38,
        temporary_flags=dict(ST_NOEXEC=True, ST_NOSUID=True, ST_NODEV=True),
        process=dict(Seccomp="2", NoNewPrivs="1", CapEff="0000000000000000"),
    )
    _need(_same(probe["inside"], inside), "probe_runtime")
    return deepcopy(probe)


def _summary(rows):
    arms = [run for t in rows for run in t["formal"].values()]
    return dict(
        tasks=len(rows),
        attempts=len(arms),
        paired=sum(t["calibrated"] for t in rows),
        matched=sum(r["matched"] for r in arms),
        partial=sum(r["reward"] is not None and 0 < r["reward"] < 1 for r in arms),
        missing=sum(r["reward"] is None for r in arms),
        empty_zero=sum(t["formal"]["noop"]["reward"] == 0 for t in rows),
        reference_full=sum(t["formal"]["reference"]["reward"] == 1 for t in rows),
    )


def validate(records: dict) -> dict:
    """Validate the decoded six-file bundle. The outer lock protects original bytes."""
    _keys(records, FILES, "inputs")
    archives = _inventory(records[_INVENTORY])
    frames = {source: _batch(records[source], source, archives) for source in _BATCHES}
    tasks = {}
    for source in (_FIRST, _MORE):
        for task, (formal, environment) in frames[source].items():
            contract = deepcopy(archives[task]["contract"])
            telemetry_sources = [f for f in (_MORE, _DIAG) if task in frames[f]]
            observations = dict(
                landlock_sources=telemetry_sources,
                landlock=deepcopy(_LANDLOCK) if telemetry_sources else None,
                declared_root=contract["verifier_user"] == "root",
                verifier_uid_zero_required=all(
                    r.get("diagnostic") == "verifier_requires_uid_zero" for r in formal.values()
                ),
            )
            tasks[task] = dict(
                target=contract["artifacts"][0],
                category=_SPECS[task][0],
                contract=contract,
                environment=environment,
                formal_source=source,
                formal=formal,
                calibrated=all(r["matched"] for r in formal.values()),
                diagnostic=None,
                setup=None,
                runtime=None,
                observations=observations,
            )
    for field in ("image", "context_sha256"):
        _need(
            len({t["environment"][field] for t in tasks.values()}) == len(tasks), "identity_alias"
        )
    for source, role in ((_DIAG, "diagnostic"), (_SETUP, "setup")):
        for task, (arms, environment) in frames[source].items():
            original = tasks[task]
            _need(_same(original["environment"], environment), "replay_environment")
            # Replay observations belong to a different invocation, never a
            # substitute for either official arm. Setup preceded the HOME change.
            if source == _DIAG:
                _need(
                    all(arms[a]["reward"] == original["formal"][a]["reward"] for a in arms),
                    "diagnostic_reward",
                )
            original[role] = arms
    tasks[_AC]["runtime"] = _runtime(records[_PROBE], tasks[_AC])
    rows = list(tasks.values())

    def group(key):
        return {
            name: _summary([t for t in rows if t[key] == name])
            for name in sorted({t[key] for t in rows})
        }

    def role(files, eligible):
        n = sum(len(frames[file]) for file in files)
        return dict(files=list(files), eligible=eligible, tasks=n, attempts=n * 2)

    return dict(
        schema="pcba.offline-receipts.v1",
        context={**_RELEASE, **_RUNTIME},
        totals=_summary(rows),
        tasks=tasks,
        by_category=group("category"),
        by_path=group("target"),
        roles=dict(
            formal=role((_FIRST, _MORE), True),
            diagnostic=role((_DIAG,), False),
            setup=role((_SETUP,), False),
            probe=dict(files=[_PROBE], eligible=False, tasks=1, attempts=0),
        ),
    )


def _object(pairs):
    obj = {}
    for k, v in pairs:
        _need(k not in obj, "duplicate_key")
        obj[k] = v
    return obj


def _invalid(_):
    raise ValueError("nonfinite")


def bound(path: Path) -> tuple[dict, dict]:
    """Read only six bounded, regular JSON files. Do not follow symlinks."""
    records = {}
    digests = {}
    try:
        directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name in FILES:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                try:
                    info = os.fstat(fd)
                    _need(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= _LIMIT, "file")
                    data = os.read(fd, _LIMIT + 1)
                    _need(len(data) == info.st_size, "file_size")
                finally:
                    os.close(fd)
                digests[name] = hashlib.sha256(data).hexdigest()
                records[name] = json.loads(
                    data.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid
                )
        finally:
            os.close(directory)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("unreadable_evidence") from exc
    return validate(records), digests


def audit(path: Path) -> dict:
    return bound(path)[0]
