"""Analytic labels set independently of the numerical solvers (see PLAN.md)."""

from ..blind import ac
from ..blind.workorder import DEV, check
from ..budget_study import diagnostic
from ..functional import spice
from .decision import assess

DIVIDER = (dict(R1=["VIN", "OUT"], R2=["VIN", "A"]), dict(R1="1k", R2="1k"))
SERIES = (
    dict(C1=["VIN", "B"], C2=["B", "OUT"], R1=["VIN", "A"]),
    dict(C1="10n", C2="10n", R1="1k"),
)
DIV_MIN = 1000 / 2010
LABELS = {
    "divider_clean": "pass",
    "divider_reject": "electrical_failure",
    "limit_inside": "pass",
    "limit_outside": "electrical_failure",
    "limit_exact": "unresolved",
    "capacitive_clean": "pass",
    "capacitive_reject": "electrical_failure",
    "open": "unresolved",
    "interrupted": "unresolved",
    "missing_probe": "unresolved",
    "duplicate_probe": "unresolved",
    "unexpected_warning": "unresolved",
    "wrong_node": "unresolved",
    "changed_deck": "unresolved",
    "wrong_voltage": "unresolved",
}


def task_for(low, floating=False):
    load = 10000 if floating else 1000
    return check(
        DEV
        | dict(
            cases=[
                dict(hz=hz, vin=1, load=load + i * 10, aux=10000, checks=dict(out=[low, 1.1]))
                for i, hz in enumerate([1000, 2000, 5000, 10000])
            ]
        )
    )


def run():
    items = []

    def record(key, task, parts, deck, log):
        _, queries = ac.deck(task, *parts)
        try:
            values = spice.observations(log, queries)
            old = (
                "pass"
                if all(lo <= values[k] <= hi for k, (_, _, _, lo, hi, _) in queries.items())
                else "electrical_failure"
            )
        except spice.SimulatorError:
            old = "runtime_error"
        result = assess(task, *parts, deck.encode(), log, old)
        items.append(dict(key=key, label=LABELS[key], original=old, **result))

    for key, low in [
        ("divider_clean", 0.49),
        ("divider_reject", 0.499),
        ("limit_inside", DIV_MIN - 1e-7),
        ("limit_outside", DIV_MIN + 1e-7),
        ("limit_exact", DIV_MIN),
        ("capacitive_clean", 0.25),
        ("capacitive_reject", 0.30),
    ]:
        floating = key.startswith("capacitive")
        task = task_for(low, floating)
        parts = SERIES if floating else DIVIDER
        text, _ = ac.deck(task, *parts)
        log = diagnostic.simulate(text)
        record(key, task, parts, text, log)
        if key == "capacitive_clean":
            for name, transform in [
                ("interrupted", log + "\nSimulation interrupted\n"),
                (
                    "missing_probe",
                    "\n".join(s for s in log.splitlines() if not s.strip().startswith("cl0 ")),
                ),
                ("duplicate_probe", log + "\ncl0 = 0.1\n"),
                ("unexpected_warning", log + "\nWarning: another issue\n"),
                ("wrong_node", log.replace("check node b_", "check node a_")),
                (
                    "wrong_voltage",
                    "\n".join(
                        "cl0 = 0.9" if s.strip().startswith("cl0 ") else s for s in log.splitlines()
                    ),
                ),
            ]:
                record(name, task, parts, text, transform)
            record("changed_deck", task, parts, text + "\n", log)
    disconnected = (dict(R1=["VIN", "B"], R2=["A", "OUT"]), DIVIDER[1])
    task = task_for(0.01)
    deck, _ = ac.deck(task, *disconnected)
    record("open", task, disconnected, deck, diagnostic.simulate(deck))
    return items


def confusion(items):
    if len(items) != len(LABELS) or {x["key"]: x["label"] for x in items} != LABELS:
        raise ValueError("controls")
    labeled = [r for r in items if r["label"] != "unresolved"]
    unsafe = [r for r in items if r["label"] == "unresolved"]
    return dict(
        known_pass=sum(r["label"] == "pass" for r in labeled),
        known_fail=sum(r["label"] == "electrical_failure" for r in labeled),
        false_accept=sum(
            r["label"] == "electrical_failure" and r["shadow"] == "pass" for r in labeled
        ),
        false_reject=sum(
            r["label"] == "pass" and r["shadow"] == "electrical_failure" for r in labeled
        ),
        abstained_on_labeled=sum(r["shadow"] == "unresolved" for r in labeled),
        must_abstain=len(unsafe),
        unsafe_decisions=sum(r["shadow"] != "unresolved" for r in unsafe),
    )
