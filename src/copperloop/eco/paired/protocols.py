"""Versioned solver comparisons shared by the CLI and archive reader."""

PROTOCOL = "eco-margin-0.7.9"
RESTART = "eco-restart-0.7.10"
REFINE = "eco-refine-0.7.11"
SAFEGUARD = "eco-safeguard-0.7.12"
RECALL = "eco-recall-0.7.13"
COUPLING = "eco-coupling-0.7.14"
HOLDOUT = "eco-holdout-0.7.15"
TRANSLATE = "eco-translate-0.7.16"
BILATERAL = "eco-bilateral-0.7.17"
ACTIONS = {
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
