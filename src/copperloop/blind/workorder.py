"""Strict, data-only public task definition and a separate development fixture."""

import json
import math
import re
from hashlib import sha256

PROTOCOL = "copperloop-three-port-1"
DEV = {
    "id": "T00",
    "title": "Differential vibration monitor",
    "source": "lab-vibration-bridge",
    "family": "bridge",
    "brief": "A differential recorder must reject slow common motion and pick up fast vibrations. Keep the A reference present at high frequency. Both channels have finite, variable input impedance.",
    "cases": [
        {
            "hz": 50,
            "vin": 1,
            "aux": 100000,
            "load": 100000,
            "checks": {"diff": [0, 0.06], "a": [0.95, 1.01]},
        },
        {"hz": 500, "vin": 1, "aux": 47000, "load": 47000, "checks": {"diff": [0.23, 0.38]}},
        {
            "hz": 5000,
            "vin": 1,
            "aux": 47000,
            "load": 47000,
            "checks": {"diff": [0.87, 1.01], "a": [0.94, 1.01]},
        },
        {
            "hz": 20000,
            "vin": 1,
            "aux": 10000,
            "load": 10000,
            "checks": {"diff": [0.85, 0.97], "a": [0.87, 0.95]},
        },
    ],
}


def canonical(obj):
    return (
        json.dumps(obj, ensure_ascii=True, sort_keys=True, allow_nan=False, indent=2) + "\n"
    ).encode()


def digest(data):
    return sha256(data).hexdigest()


def parse(data):
    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError("duplicate_key")
        return dict(pairs)

    return json.loads(data, object_pairs_hook=unique)


def _number(x, lo, hi):
    return type(x) in (int, float) and lo <= x <= hi and math.isfinite(x)


def check(task):
    if not isinstance(task, dict) or task.keys() != DEV.keys():
        raise ValueError("brief_fields")
    if not all(
        isinstance(task[k], str) and 0 < len(task[k].strip()) <= 2048
        for k in ("id", "family", "source", "title", "brief")
    ):
        raise ValueError("brief_text")
    if not re.fullmatch(r"[A-Z][0-9]{2}", task["id"]) or not re.fullmatch(
        r"[a-z0-9-]{3,80}", task["source"]
    ):
        raise ValueError("brief_id")
    family = task["family"]
    probes = {"bridge": {"diff", "a", "out"}, "mix": {"out"}, "split": {"out", "a"}}
    cases = task["cases"]
    if family not in probes or not isinstance(cases, list) or not 4 <= len(cases) <= 7:
        raise ValueError("brief_family")
    for c in cases:
        if not isinstance(c, dict) or c.keys() != DEV["cases"][0].keys():
            raise ValueError("case_fields")
        if not (
            type(c["hz"]) is int
            and 10 <= c["hz"] <= 100000
            and _number(c["vin"], -5, 5)
            and _number(c["load"], 1000, 1e6)
            and _number(c["aux"], *(-5, 5) if family == "mix" else (1000, 1e6))
        ):
            raise ValueError("case_range")
        checks = c["checks"]
        if (
            not isinstance(checks, dict)
            or not checks
            or not checks.keys() <= probes[family]
            or (family == "split" and checks.keys() != probes[family])
        ):
            raise ValueError("case_probes")
        for v in checks.values():
            if (
                not isinstance(v, list)
                or len(v) != 2
                or not all(_number(x, 0, 20) for x in v)
                or v[0] >= v[1]
            ):
                raise ValueError("case_interval")
    hz = [c["hz"] for c in cases]
    if max(hz) < 10 * min(hz) or len({c["load"] for c in cases}) < 2:
        raise ValueError("case_diversity")
    if family == "mix" and not any(
        x["vin"] * y["aux"] != y["vin"] * x["aux"] for x in cases for y in cases
    ):
        raise ValueError("dependent_drives")
    return task
