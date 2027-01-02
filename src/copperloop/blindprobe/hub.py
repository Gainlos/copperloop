"""Local calibration adapter for the previously surveyed stock fixture."""

from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..lineage import runtime
from ..servicebench import matrix, policy, runner
from . import instrument, transfer

STOCK = sorted(policy.STOCK)


def parts(levels):
    return policy.changes(tuple(STOCK[x] for x in levels))


def meter(name):
    settings = policy.conditions(policy.SELECTED[name])

    def read(levels):
        return matrix.outcomes(settings, [tuple(STOCK[i] for i in levels)])[0].tolist()

    return instrument.Meter([len(STOCK)] * 6, [STOCK.index(x) for x in policy.FITTED], 2, read)


def spec(folder, image):
    runner.load(folder.parent / "v85")
    return dict(
        client=transfer.identity(),
        adapter=digest(Path(__file__).read_bytes()),
        plan=digest((folder / "PLAN.md").read_bytes()),
        image=runtime.inspect(image),
        orders=list(policy.SELECTED),
        source=runner.LOCK,
        stock=pin(STOCK),
    )
