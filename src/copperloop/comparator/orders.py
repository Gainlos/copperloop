"""Only the public loads and electrical limits belong in the participant input."""

from ..transferlab.contract import need

INITIAL = ["TLV7031DBVR", 100, 100, 330, 0]
TARGET = "TLV7041DBVR"
FIXTURES = {
    "normal": (100, 0.50),
    "heavy": (47, 0.50),
    "limited": (47, 0.22),
    "tight": (47, 0.18),
    "medium": (68, 0.18),
    "light": (220, 0.18),
    "left": (47, 0.25),
    "right": (220, 0.25),
    "eco": (220, 0.15),
    "quiet": (100, 0.12),
    "sleep": (220, 0.10),
}
ORDERS = {
    "C1": ("normal",),
    "C2": ("heavy",),
    "C3": ("limited",),
    "C4": ("medium", "light"),
    "C5": ("left", "right"),
    "C6": ("tight",),
    "C7": ("left", "eco"),
    "C8": ("quiet",),
    "C9": ("sleep",),
}
FEASIBLE = ("C1", "C2", "C3", "C4", "C5", "C8", "C9")
MODES = ("replace", "pull", "nominal", "joint")
BUDGET = 12288000


def labels(job):
    names = job.split(",")
    need(names == sorted(set(names)) and all(k in FIXTURES for k in names), "fixture")
    return names


def verdict(model, sim):
    if sim["status"] != "confirmed":
        return "unresolved"
    return "pass" if model["status"] == "pass" else "functional_failure"


MAP = {
    "C1": "pullup",
    "C2": "feedback",
    "C3": "divider",
    "C4": "shared_three",
    "C5": "shared_one",
    "C6": "impossible_single",
    "C7": "shared_conflict",
    "C8": "quiet",
    "C9": "sleep",
}
