"""Metered local decision trajectories, in a canonical order for comparison."""

import gzip
from pathlib import Path

from ..blind.workorder import digest
from ..stresstest import meter, study
from ..transferlab.contract import need
from . import cases
from . import participant as agent


def protocol(folder):
    mods = (agent, agent.ordinal, agent.tests, meter, study, cases, cases.hub, cases.lever)
    return dict(
        program={m.__name__: digest(Path(m.__file__).read_bytes()) for m in mods},
        driver=digest(Path(__file__).read_bytes()),
        plan=digest((folder / "PLAN.md").read_bytes()),
        arms=list(agent.ARMS),
        budgets=list(cases.BUDGETS),
    )


def simulate(case, arm, budget, memo=None):
    spec = cases.statement(case, budget)
    family, name, _ = case
    events = []

    def read(levels, point):
        selection = cases.parts(family, levels)
        if family == "lever":
            values = meter.lever(selection, point)
        else:
            policy = cases.hub
            setup = policy.conditions(policy.SELECTED[name.split(".")[0]])
            values = meter.hub(setup, selection, point)
        events.append([list(levels), list(point), values])
        return values

    answer = agent.execute(spec, arm, read, memo)
    need(0 < len(events) <= budget, "measurements")
    return dict(answer=answer, events=events)


def run(path, reverse):
    population = cases.benchmark()
    jobs = [(str(k), a) for k in cases.BUDGETS for a in agent.ARMS]
    logs = {}
    for j, case in enumerate(population[::-1] if reverse else population, 1):
        memo = {}
        trials = {
            n + "/" + arm: simulate(case, arm, int(n), memo)
            for n, arm in (jobs[::-1] if reverse else jobs)
        }
        logs[case[1]] = study.line(dict(case=case, sessions=trials))
        if not j % 100:
            print(j, flush=True)
    raw = b"".join(logs[k] for _, k, _ in population)
    with path.open("xb") as f:
        f.write(gzip.compress(raw, mtime=0, compresslevel=6))
    return digest(raw)
