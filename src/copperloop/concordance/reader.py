"""Submit a blinded case to the revised independent schematic check."""

from pathlib import Path

from ..engineering import review
from ..transferlab import native
from ..transferlab.contract import need
from . import grounded


def grade(cfg, root):
    del root
    before = review.files(Path("/pristine"))
    after = review.files(Path("/delivery"))
    need(
        cfg["mode"] == "controlled"
        and "channels.json" not in after
        and review.fingerprint(after) == cfg["submitted"],
        "submission",
    )
    return grounded.judge(before, after, cfg["paths"], cfg["job"])


if __name__ == "__main__":
    native.serve(grade)
