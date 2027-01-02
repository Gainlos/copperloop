"""Read redacted final-stage reports without admitting any new benchmark score."""

import re

from ..blind.workorder import canonical, digest
from ..transferlab.contract import need
from . import receipts

ERRORS = (
    "build policy could not be installed",
    "failed to map segment",
    "file system is read-only",
    "read-only file system",
    "permission denied",
    "operation not permitted",
    "function not implemented",
    "no such file",
    "no module named",
    "cannot open shared object file",
    "exec format error",
    "segmentation fault",
    "signal 11",
    "timed out",
    "timeout",
    "aborted",
    "failed to converge",
    "ngspice failed",
    "ngspice exited",
    "no parseable native",
    "infrastructure_error",
    "unscored",
    "importerror",
    "modulenotfounderror",
    "runtimeerror",
    "assertionerror",
    "keyerror",
    "valueerror",
    "oserror",
    "traceback",
)
_ISSUES = {"timeout", "malformed submission or reward"}
_ENV = ("platform", "runtime_user", "docker_engine")
_TOOLS = ("kicad-cli", "ngspice", "arm-none-eabi-gcc", "python")
_LOCAL = ("runtime_uid", "landlock_abi", "landlock_errno")
_SOURCE = ("dataset", "revision", "manifest_sha256")


def token(value, regex):
    need(type(value) is str and len(value) <= 512 and re.fullmatch(regex, value), "invalid_label")


def pair(record, task):
    need(type(record) is list and len(record) == 2, "incomplete_pair")
    scores = {}
    for i, arm in enumerate(("noop", "reference")):
        r = record[i]
        need(type(r) is dict, "trial")
        fields = {"arm", "expected", "reward", "matched", "seconds"}
        optional = {"diagnostic", "phase", "error", "diagnostic_markers"}
        need(fields <= r.keys() and r.keys() <= fields | optional, "trial_keys")
        need(r["arm"] == arm and type(r["expected"]) is int and r["expected"] == i, "arm")
        score = r["reward"]
        need(
            r["matched"] is (score == i) and receipts._finite(r["seconds"]) and r["seconds"] >= 0,
            "matched",
        )
        if score is not None:
            need(
                receipts._finite(score)
                and 0 <= score <= 1
                and r.keys().isdisjoint({"diagnostic", "error", "phase"}),
                "score",
            )
        else:
            msg = r.get("error")
            need(type(msg) is str and len(msg) <= 160, "absent_reason")
            code = re.fullmatch(r"docker run exited -?[0-9]{1,4} \(([a-z0-9_ ]+)\)", msg)
            need(msg in _ISSUES or (code and code[1] in (*ERRORS, "unknown")), "unknown_error")
            if "phase" in r:
                need(
                    r["phase"] in ("producer", "verifier")
                    and (arm == "reference" or r["phase"] == "verifier"),
                    "phase",
                )
            if "diagnostic" in r:
                need(
                    r["diagnostic"] == "verifier_requires_uid_zero"
                    and r.get("phase") == "verifier"
                    and task == "ht-ktl-v2.0-upgrade"
                    and msg.startswith("docker run exited 1 ("),
                    "diagnostic",
                )
        if "diagnostic_markers" in r:
            marks = r["diagnostic_markers"]
            need(
                type(marks) is list
                and len(marks) <= len(ERRORS)
                and all(v in ERRORS for v in marks)
                and len(set(marks)) == len(marks),
                "markers",
            )
        scores[arm] = score
    return scores


def delta(original, current, keys, prefix=""):
    return [prefix + k for k in keys if original[k] != current[k]]


def _result(ledger, frame, row):
    required = {"task", "zip_sha256", "base", "context_sha256", "image", "tools", "runs"}
    need(
        type(row) is dict and (row.keys() == required or row.keys() == required | set(_LOCAL)),
        "result_fields",
    )
    key = row["task"]
    need(type(key) is str and key in ledger["tasks"], "unknown_task")
    baseline = ledger["tasks"][key]
    old = baseline["environment"]
    tools = row["tools"]
    need(type(tools) is dict and tools.keys() == set(_TOOLS), "tool_names")
    for v in tools.values():
        token(v, r"absent|(?:ngspice-|Python )?[0-9]+(?:\.[0-9]+)+")
    for k in ("zip_sha256", "context_sha256"):
        receipts._id(row[k])
    receipts._id(row["image"], "sha256:")
    token(row["base"], r"[a-z0-9./_-]+@sha256:[0-9a-f]{64}")
    if "runtime_uid" in row:
        uid, abi, issue = (row[k] for k in _LOCAL)
        need(type(uid) is int and str(uid) == frame["runtime_user"].split(":")[0], "run_identity")
        need(
            (abi is None and type(issue) is int and issue > 0)
            or (
                type(abi) is int
                and abi >= 0
                and (issue is None or (type(issue) is int and issue == 0))
            ),
            "landlock",
        )
    scores = pair(row["runs"], key)
    for field in ("zip_sha256", "image", "context_sha256"):
        if row[field] != old[field]:
            need(
                all(
                    other["environment"][field] != row[field] for other in ledger["tasks"].values()
                ),
                "cross_task_artifact",
            )
    previous = {arm: r["reward"] for arm, r in baseline["formal"].items()}
    identity = delta(ledger["context"], frame, _SOURCE) + delta(
        old, row, ("zip_sha256", "context_sha256")
    )
    changes = delta(ledger["context"], frame, _ENV) + delta(old, row, ("base", "image"))
    changes += delta(old["tools"], tools, _TOOLS, "tools.")
    probe = baseline["observations"]["landlock"]
    if probe and "runtime_uid" in row:
        changes += delta(probe, row, _LOCAL)
    classification = (
        "changed_task" if identity else "changed_environment" if changes else "same_recorded_fields"
    )
    return key, dict(
        comparability=classification,
        task_fields=identity,
        environment_fields=changes,
        partial_environment=not (probe and "runtime_uid" in row),
        previous=previous,
        incoming=scores,
        changed=[k for k in scores if previous[k] != scores[k]],
        complete=None not in scores.values(),
        pair_matches=scores == {"noop": 0, "reference": 1},
        provenance="unverified_import",
        eligible=False,
    )


def compare(ledger, frame):
    """Same recorded fields do not prove that the host, submitter or verifier is genuine."""
    need(
        type(frame) is dict and frame.keys() == ledger["context"].keys() | {"results"},
        "formal_header",
    )
    need(frame["mode"] == ledger["context"]["mode"], "stage")
    receipts._id(frame["manifest_sha256"])
    token(frame["revision"], r"[0-9a-f]{40}")
    token(frame["dataset"], r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
    token(frame["platform"], r"linux/[a-z0-9_]+")
    token(frame["runtime_user"], r"[0-9]+:[0-9]+")
    token(frame["docker_engine"], r"[0-9]+(?:\.[0-9]+)+")
    need(type(frame["results"]) is list and 1 <= len(frame["results"]) <= 10, "row_count")
    comparisons = {}
    for row in frame["results"]:
        key, result = _result(ledger, frame, row)
        need(key not in comparisons, "duplicate_task")
        comparisons[key] = result
    return dict(
        schema="external-import-review-1",
        incoming=digest(canonical(frame)),
        previous_pairs=ledger["totals"]["paired"],
        admitted=0,
        official_runs=0,
        omitted=sorted(ledger["tasks"].keys() - comparisons.keys()),
        rows=comparisons,
    )
