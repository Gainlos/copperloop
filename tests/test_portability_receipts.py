"""Offline mutation tests for the public calibration ledger. No runners or caches."""

import json
import math
import os
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from copperloop.portability import receipts

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[0] / "docs/evaluation/external"
INV, FIRST, MORE, DIAG, SETUP, PROBE = receipts.FILES
AC = "ac-mx-v1-design"
KTL = "ht-ktl-v2.0-upgrade"
HUB = "dw-hub-v2.0-upgrade"
DOCK = "rf-dock-v0.1-design"


def assign(data, path, value):
    for key in path[:-1]:
        data = data[key]
    data[path[-1]] = value


class ReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = {k: json.loads((EVIDENCE / k).read_bytes()) for k in receipts.FILES}

    def reject(self, edits):
        for path, value in edits:
            with self.subTest(path=path, value=value):
                sample = deepcopy(self.inputs)
                assign(sample, path, value)
                with self.assertRaises(ValueError):
                    receipts.validate(sample)

    def test_public_report(self):
        report = receipts.audit(EVIDENCE)
        self.assertEqual(report, receipts.validate(self.inputs))
        self.assertEqual(report, json.loads(json.dumps(report, allow_nan=False)))
        self.assertEqual(
            report["totals"],
            dict(
                tasks=10,
                attempts=20,
                paired=3,
                matched=11,
                partial=2,
                missing=7,
                empty_zero=8,
                reference_full=3,
            ),
        )
        for group, sizes in (
            ("by_category", {"design": (2, 4), "upgrade": (1, 3), "change": (0, 3)}),
            ("by_path", {"/app/submission": (2, 9), "/app/output": (1, 1)}),
        ):
            actual = report[group]
            self.assertEqual({k: (v["paired"], v["tasks"]) for k, v in actual.items()}, sizes)
            for key, total in report["totals"].items():
                self.assertEqual(sum(item[key] for item in actual.values()), total)
        roles = report["roles"]
        self.assertEqual([k for k, v in roles.items() if v["eligible"]], ["formal"])
        self.assertEqual(
            {k: v["attempts"] for k, v in roles.items()},
            dict(formal=20, diagnostic=8, setup=2, probe=0),
        )

    def test_observations_have_local_scope(self):
        rows = receipts.validate(self.inputs)["tasks"]
        self.assertEqual([k for k, v in rows.items() if v["runtime"]], [AC])
        self.assertEqual([k for k, v in rows.items() if v["target"] == "/app/output"], [DOCK])
        self.assertEqual(
            [k for k, v in rows.items() if v["observations"]["verifier_uid_zero_required"]], [KTL]
        )
        self.assertEqual(sum(v["observations"]["declared_root"] for v in rows.values()), 6)
        self.assertEqual(
            sum(v["calibrated"] and v["observations"]["declared_root"] for v in rows.values()), 3
        )
        measured = [v for v in rows.values() if v["observations"]["landlock"]]
        self.assertEqual(len(measured), 9)
        self.assertEqual(sum(v["calibrated"] for v in measured), 2)
        self.assertIsNone(rows[HUB]["observations"]["landlock"])
        self.assertEqual(rows[AC]["observations"]["landlock_sources"], [DIAG])
        self.assertEqual(rows[AC]["formal"]["reference"]["error"], "docker run exited 1 (unknown)")
        self.assertIn("infrastructure_error", rows[AC]["diagnostic"]["reference"]["error"])
        self.assertIsNone(rows[AC]["formal"]["reference"]["reward"])

    def test_immutable_inputs_and_nonconstant_totals(self):
        sample = deepcopy(self.inputs)
        report = receipts.validate(sample)
        report["tasks"][DOCK]["formal"]["reference"]["reward"] = 0
        report["tasks"][AC]["runtime"]["inside"]["uid"] = 0
        self.assertEqual(self.inputs, sample)
        # A self-consistent, synthetic change is reduced from observed scores.
        # Only the outer lock can establish that these are the original bytes.
        sample[FIRST]["results"][1]["runs"][1].update(reward=0.5, matched=False)
        stats = receipts.validate(sample)["totals"]
        self.assertEqual((stats["paired"], stats["partial"]), (2, 3))

    def test_identity_order_and_completeness(self):
        for file in receipts.FILES:
            r = deepcopy(self.inputs)
            del r[file]
            with self.assertRaises(ValueError):
                receipts.validate(r)
        for name, key in (
            (INV, "archives"),
            (FIRST, "results"),
            (MORE, "results"),
            (DIAG, "results"),
            (SETUP, "results"),
        ):
            rows = self.inputs[name][key]
            variants = (rows[:-1], [*rows, rows[0]], tuple(rows))
            if len(rows) > 1:
                variants += (rows[::-1], [rows[0], *rows[:-1]])
            self.reject([((name, key), variant) for variant in variants])
        r = deepcopy(self.inputs)
        r[FIRST], r[DIAG] = r[DIAG], r[FIRST]
        with self.assertRaises(ValueError):
            receipts.validate(r)
        self.reject(
            [
                ((DIAG, "purpose"), "formal"),
                ((MORE, "platform"), "linux/arm64"),
                ((INV, "revision"), "main"),
                ((FIRST, "runtime_user"), "root"),
                ((SETUP, "docker_engine"), "unknown"),
                ((FIRST, "mode"), "harbor"),
                ((INV, "archives", 0, "members"), True),
                ((INV, "archives", 0, "bytes"), 1),
                ((INV, "archives", 0, "file"), "tasks/../fake.zip"),
            ]
        )

    def test_contract_drift_and_path_swaps(self):
        prefix = (INV, "archives", 3, "contract")
        self.reject(
            [
                (prefix + (k,), value)
                for k, value in {
                    "artifacts": ["/app/submission"],
                    "verifier_user": "65532:65532",
                    "agent_user": "root",
                    "network": "default",
                    "verifier_mode": "same",
                    "platform": "linux/arm64",
                    "cpus": 2.0,
                    "memory_mb": 2048,
                    "agent_seconds": 7200,
                    "steps": ["layout"],
                    "build_seconds": 0,
                    "verifier_seconds": 3600,
                    "storage_mb": True,
                    "sandbox_markers": ["landlock"],
                }.items()
            ]
        )
        # Preserve the aggregate 9/1 handoff counts but exchange target owners.
        r = deepcopy(self.inputs)
        a, b = (r[INV]["archives"][i]["contract"] for i in (0, 3))
        a["artifacts"], b["artifacts"] = b["artifacts"], a["artifacts"]
        with self.assertRaises(ValueError):
            receipts.validate(r)

    def test_valid_looking_identifiers_are_not_interchangeable(self):
        diag = (DIAG, "results", 1)
        peer = self.inputs[DIAG]["results"][2]
        self.reject([(diag + (k,), peer[k]) for k in ("image", "zip_sha256", "context_sha256")])
        self.reject(
            [
                (diag + ("runtime_uid",), 0),
                (diag + ("landlock_errno",), 0),
                (diag + ("landlock_abi",), 5),
                (diag + ("tools", "arm-none-eabi-gcc"), "absent"),
                ((MORE, "results", 3, "tools", "ngspice"), "ngspice-44.3"),
                ((FIRST, "results", 1, "base"), peer["base"]),
                ((SETUP, "results", 0, "image"), peer["image"]),
                ((MORE, "results", 3, "context_sha256"), peer["context_sha256"]),
                ((FIRST, "results", 1, "image"), "sha256:fake"),
            ]
        )
        # Change both ZIP pointers to agree with each other. Manifest still binds them.
        r = deepcopy(self.inputs)
        r[INV]["archives"][0]["sha256"] = r[MORE]["results"][3]["zip_sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "manifest"):
            receipts.validate(r)

    def test_control_pairs_and_scores(self):
        prefix = (FIRST, "results", 1, "runs")
        arm = prefix + (1,)
        pair = self.inputs[FIRST]["results"][1]["runs"]
        self.reject(
            [
                (prefix, pair[::-1]),
                (prefix, pair[:1]),
                (prefix, [pair[0], pair[0]]),
                (arm + ("arm",), "noop"),
                (arm + ("expected",), True),
                (arm + ("expected",), 0),
                (arm + ("matched",), 1),
                (arm + ("matched",), False),
                (arm + ("seconds",), 0),
                (arm + ("seconds",), math.inf),
                (arm + ("seconds",), True),
                (arm + ("reward",), True),
                (arm + ("reward",), None),
                (arm + ("reward",), "1"),
                (arm + ("reward",), math.nan),
                (arm + ("reward",), math.inf),
                (arm + ("reward",), 1.01),
                (arm + ("reward",), -0.01),
                (arm + ("reward",), 0.9),
                ((FIRST, "results", 0, "runs", 1, "reward"), 0.15),
                ((MORE, "results", 1, "runs", 0, "reward"), 0.0),
            ]
        )

    def test_evidence_cannot_be_reassigned(self):
        r = self.inputs[DIAG]["results"]
        self.reject(
            [
                (
                    (DIAG, "results", 0, "runs", 1, "diagnostic_markers"),
                    r[1]["runs"][1]["diagnostic_markers"],
                ),
                ((DIAG, "results", 3, "runs", 1, "error"), r[2]["runs"][1]["error"]),
                ((MORE, "results", 6, "runs", 1, "diagnostic"), "unknown"),
                ((MORE, "results", 5, "runs", 1, "phase"), "reference"),
                ((FIRST, "results", 0, "runs"), self.inputs[SETUP]["results"][0]["runs"]),
                ((FIRST, "results", 2, "runs"), r[3]["runs"]),
                ((PROBE, "image"), r[2]["image"]),
                ((PROBE, "task"), r[2]["task"]),
                ((PROBE, "inside", "uid"), 0),
                ((PROBE, "inside", "temporary_flags", "ST_NOEXEC"), 1),
                ((PROBE, "inside", "process", "Seccomp"), "0"),
                ((PROBE, "docker", "Privileged"), True),
                ((PROBE, "docker", "MemorySwap"), 0),
                ((PROBE, "docker", "NetworkMode"), "bridge"),
            ]
        )
        sample = deepcopy(self.inputs)
        sample[PROBE].update(image=r[2]["image"], task=r[2]["task"])
        with self.assertRaises(ValueError):
            receipts.validate(sample)

    def test_public_reader_only_loads_named_inputs(self):
        calls = []
        original = os.open

        def observe(name, *args, **kwargs):
            calls.append(name)
            return original(name, *args, **kwargs)

        with patch.object(receipts.os, "open", observe):
            receipts.audit(EVIDENCE)
        self.assertEqual(calls, [EVIDENCE, *receipts.FILES])
        # Inject same-length invalid content without touching the stored files.
        real_read = os.read
        for text in (b'{"a":1,"a":1}', b'{"bad":NaN}', b'{"bad":Infinity}', b"{", b"\xff"):

            def inject(fd, n, malformed=text):
                return malformed.ljust(len(real_read(fd, n)), b" ")

            with patch.object(receipts.os, "read", inject), self.assertRaises(ValueError):
                receipts.audit(EVIDENCE)


if __name__ == "__main__":
    unittest.main()
