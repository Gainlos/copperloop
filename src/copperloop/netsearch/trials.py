"""Precommitted independent stock orders with bounded meter access."""

import gzip
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..docking.contract import pin
from ..transferlab.contract import need
from . import instrument, participant
from . import inventory as inv


def identity(folder):
    mods = (participant, participant.tests, instrument, inv, instrument.analytic)
    return dict(
        plan=digest((folder / "PLAN.md").read_bytes()),
        program={m.__name__: digest(Path(m.__file__).read_bytes()) for m in mods},
        selection=list(inv.selected()),
        methods=list(inv.ARMS),
        limit=inv.BUDGET,
        interface=instrument.SCHEMAS,
    )


def trial(index, arm):
    service = instrument.Service(index)
    outcome = participant.act(service.ask, arm)
    need(outcome == service.decision and len(service.ledger) == len(service.seen) + 2, "answer")
    return dict(
        answer=outcome,
        trace=pin(service.ledger),
        events=[
            [a["args"]["topology"], a["args"]["design"], a["args"]["point"], a["reply"]["margins"]]
            for a in service.ledger[1:-1]
        ],
    )


def run(out, reverse=False):
    instrument.measure.cache_clear()
    jobs = [(idx, arm) for idx in inv.selected() for arm in inv.ARMS]
    records = {}
    for idx, arm in jobs[::-1] if reverse else jobs:
        records.setdefault(str(idx), {})[arm] = trial(idx, arm)
    raw = canonical(records)
    with out.open("xb") as stream:
        stream.write(gzip.compress(raw, mtime=0))
    return digest(raw)
