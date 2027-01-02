"""Worker entry point. Never pass unchecked participant data to a native process."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, parse
from ..engineering import review
from ..filterbench.project import Project
from ..suite.pack import require
from . import electrical, package, readback


def grade(cfg, root):
    files = review.files(Path("/delivery"))
    base = Project(cfg["paths"], review.files(Path("/pristine")), {})
    require(
        cfg["submitted"] == review.fingerprint(files) and cfg["source"] == base.source(),
        "input_identity",
    )
    try:
        receipt = package.verify(base, files)
    except ValueError as exc:
        return dict(status="invalid_delivery", issue=str(exc))
    inspected = readback.inspect(base, files, root)
    payload = dict(receipt=receipt, physical=inspected)
    if not all(inspected["checks"].values()):
        return payload | dict(status="physical_failure")
    if cfg["mode"] == "physical":
        return payload | dict(status="physical_only")
    if cfg["mode"] == "engine_outage":
        os.environ["PATH"] = "/no-engine"
    measured = electrical.verify(inspected["parts"], root / "circuit")
    electrical.audit(inspected["parts"], measured)
    return payload | dict(status=measured["status"], electrical=measured)


def main():
    cfg = parse(sys.stdin.buffer.read(16384))
    with TemporaryDirectory() as tmp:
        try:
            result = grade(cfg, Path(tmp))
        except (
            OSError,
            RuntimeError,
            ValueError,
            ArithmeticError,
            KeyError,
            TypeError,
            IndexError,
        ) as exc:
            reason = str(exc)
            result = dict(
                status="unresolved",
                issue=reason if len(reason) <= 60 and reason.isidentifier() else type(exc).__name__,
            )
        print(canonical(result).decode(), end="")


if __name__ == "__main__":
    main()
