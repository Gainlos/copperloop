"""Endpoint for the static reader. Pass it only the two project snapshots and the task."""

from pathlib import Path

from ..engineering import review
from ..transferlab import native
from ..transferlab.contract import need
from . import judge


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
    return judge.judge(before, after, cfg["paths"], cfg["job"])


if __name__ == "__main__":
    native.serve(grade)
