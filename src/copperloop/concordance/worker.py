"""Obtain the masked-item witness during the same native save as the grade."""

from pathlib import Path

from ..blind.workorder import parse
from ..transferlab import native
from ..transferlab.contract import need
from . import proof


def grade(cfg, root):
    need(cfg["mode"] == "grade", "worker_mode")
    report = native.grade(cfg, root)
    path = root / "delivery" / Path(cfg["paths"]["pcb"]).parent
    erc, drc = [parse((path / name).read_bytes()) for name in ("erc.json", "drc.json")]
    packet = proof.build(erc, drc)
    need(
        proof.audit(packet)["raw"] == report["physical"]["after"]["diagnostics"],
        "detached_evidence",
    )
    return dict(status="observed", grade=report, packet=packet)


if __name__ == "__main__":
    native.serve(grade)
