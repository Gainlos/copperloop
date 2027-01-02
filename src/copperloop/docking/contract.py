"""Common claims made by the locked production and verification pipeline."""

import json
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..revision import core
from ..transferlab.contract import need
from . import delivery

ARMS = ("noop", "reference", "independent")
SRC = Path(delivery.__file__).parent
FILES = (*delivery.CODE, "contract.py", "candidate.py")
CONTROL = ("pcba_dock.py", "pcba_public.py", "pcba_public_controls.py")


def pin(obj):
    return digest(canonical(obj))


def seal(folder, root, visible, row, receipt, checks, context, image, native, revision):
    return dict(
        schema="public-dock-1",
        task="rf-dock-v0.1-design",
        dataset="hhhhhhejia/PCBA-Bench",
        revision=revision,
        license="cc-by-4.0",
        zip_sha256=row["sha256"],
        base=row["contract"]["base"],
        context=context,
        image=image,
        native=native,
        visible=visible,
        program=program(),
        drivers={file: digest((root / "ci" / file).read_bytes()) for file in CONTROL},
        plan=digest((folder / "PLAN.md").read_bytes()),
        receipt=receipt,
        checks=checks,
        batches=2,
        order=list(ARMS),
        uid=65532,
        network=False,
        verifier_declared=row["contract"]["verifier_user"],
        timeout=dict(producer=120, reference=120, verifier=row["contract"]["verifier_seconds"]),
        seconds="includes preparation after probe; independent includes two native checks",
        source="developer-built deterministic circuit",
        population="one public development item",
    )


def program():
    return {f: digest((SRC / f).read_bytes()) for f in FILES}


def read(folder, expected):
    record = core._read_record(folder / "protocol.json")
    need(pin(record) == expected, "dock_protocol")
    need(
        record["plan"] == digest((folder / "PLAN.md").read_bytes())
        and record["program"] == program(),
        "dock_code",
    )
    return record


def reward(raw, diagnostics):
    rows = raw.splitlines()
    need(len(rows) in {1, 2}, "reward_lines")
    if len(rows) == 2:
        hints = json.loads(rows[0])
        need(
            type(hints) is list
            and hints
            and all(type(k) is str and k in diagnostics for k in hints),
            "hint",
        )
    else:
        hints = []
    values = json.loads(rows[-1])
    need(
        type(values) is list
        and len(values) == 2
        and all(type(n) in (int, float) and 0 <= n <= 1 for n in values)
        and abs(values[0] - values[1]) <= 0.0000005,
        "reward_pair",
    )
    return dict(reward=float(values[0]), pair=values, hints=hints)
