"""A frozen extension of D04, kept separate from all earlier controls."""

from dataclasses import replace

from ..design.contract import TASKS, Brief
from ..functional.spec import Check, Scenario, voltage

ORIGINAL = TASKS["D04"]
SAG, BURST = ORIGINAL.scenarios
EARLY = replace(SAG, checks=(*SAG.checks, voltage(20, 4.975, 5)))
COMBINED = replace(
    SAG,
    key="combined",
    sink_a=BURST.sink_a,
    checks=tuple(voltage(t, 4.75, 5) for t in range(25, 1001, 25)),
)
SHORT = Scenario("near_short", 5, 5, 0, 1, 0, (Check("isupply", 100, 0, 0.02),))
STRESS = Brief(
    "D05",
    "Protect a sensor rail during separate and simultaneous supply and load transients. "
    "Meet the early hold-up window, preserve recovery and limit current into a near-short.",
    (EARLY, BURST, COMBINED, SHORT),
)
