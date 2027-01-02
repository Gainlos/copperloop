"""Offline evidence bundle CLI. Both source archives remain read-only."""

import json
from hashlib import sha256
from pathlib import Path

from shapely.errors import GEOSException

from . import audit_diff, comparison, diagnostics
from .audit import require
from .session import compact

FORMAT = "copperloop-diagnosis-1"


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON member")
    return obj


def _read(path):
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=_unique)
    compact(data)  # Reject NaN and Infinity even in optional metadata.
    require(isinstance(data, dict) and isinstance(data.get("kicad"), str), "archive metadata")
    return data, dict(name=path.name, sha256=sha256(raw).hexdigest(), kicad=data["kicad"])


def build(source, candidate=None):
    """Use the original validators before any diagnosis or comparison."""
    try:
        data, ref = _read(source)
        inputs = [ref]
        if candidate is not None:
            after, ref2 = _read(candidate)
            inputs.append(ref2)
            result = audit_diff.compare(data, after)
        elif data.get("plan", {}).get("protocol") == comparison.PROTOCOL:
            result = diagnostics.paired(data)
        else:
            from ..eco import study
            from .eco_diagnostics import eco

            require(data.get("protocol") == study.PROTOCOL, "unsupported diagnosis protocol")
            result = eco(data)
    except (
        KeyError,
        AttributeError,
        TypeError,
        IndexError,
        RecursionError,
        ArithmeticError,
        GEOSException,
    ) as exc:
        raise ValueError("Malformed evaluation evidence") from exc
    return dict(format=FORMAT, evidence="offline_archive", sources=inputs, **result)


def run(args):
    if args.out.exists():
        raise ValueError("Choose a fresh evidence output directory")
    result = build(args.summary, getattr(args, "candidate", None))
    template = Path(__file__).with_name("evidence.html").read_text(encoding="utf-8")
    html = template.replace("__EVIDENCE_JSON__", compact(result).replace("<", r"\u003c"))
    args.out.mkdir(parents=True)
    (args.out / "evidence.json").write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8"
    )
    (args.out / "index.html").write_text(html, encoding="utf-8")
    s = result["summary"]
    print(compact(s))
    if result["kind"] == "audit":
        return int(
            bool(
                s["changed"]
                or s["policy_disagreements"]
                or any(
                    s["after"][k]
                    for k in ("false_accepts", "false_rejects", "wrong_reasons", "map_errors")
                )
            )
        )
    return 0
