"""Versioned solver comparisons shared by the CLI and archive reader."""

from .midi import ALL_PAIRS as DEVELOPMENT
from .midi import HOLDOUTS
from .orders import PAIRS
from .thermo import UNSEEN

ALL_PAIRS = DEVELOPMENT | UNSEEN

PROTOCOL = "eco-margin-0.7.9"
RESTART = "eco-restart-0.7.10"
REFINE = "eco-refine-0.7.11"
SAFEGUARD = "eco-safeguard-0.7.12"
RECALL = "eco-recall-0.7.13"
COUPLING = "eco-coupling-0.7.14"
HOLDOUT = "eco-holdout-0.7.15"
TRANSLATE = "eco-translate-0.7.16"
BILATERAL = "eco-bilateral-0.7.17"
THERMOSTAT = "eco-thermo-0.7.22"
PERSISTENCE = "eco-persistence-0.7.23"
ACTIONS = {
    "persistence": PERSISTENCE,
    "thermo": THERMOSTAT,
    "bilateral": BILATERAL,
    "translate": TRANSLATE,
    "holdout": HOLDOUT,
    "coupling": COUPLING,
    "recall": RECALL,
    "safeguard": SAFEGUARD,
    "margin": PROTOCOL,
    "restart": RESTART,
    "refine": REFINE,
}


def registry(protocol):
    """Each comparison retains its original board set when a new order is added."""
    if protocol == PERSISTENCE:
        return ALL_PAIRS
    if protocol == THERMOSTAT:
        return UNSEEN
    if protocol in (TRANSLATE, BILATERAL):
        return DEVELOPMENT
    return HOLDOUTS if protocol == HOLDOUT else PAIRS
