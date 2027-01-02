"""Native examination. Bind the PCB, program and switched-capacitor observations."""

from pathlib import Path

from ..engineering import review
from ..multiplex import native
from ..transferlab.contract import need
from ..transferlab.native import serve
from . import contract, dynamic, switch


def grade(cfg, root):
    order, version = cfg["job"].split("/")
    hold, deadline, _ = contract.ORDERS[order]
    job = "balanced/" + version
    # The static worker checks identity over the *whole* delivery, including code.
    static = native.grade(cfg | {"job": job}, root)
    files = review.files(Path("/delivery"))
    need(review.fingerprint(files) == cfg["submitted"], "reread")
    raw = files.pop(contract.ROM, b"")
    static.update(job=job, submitted=review.fingerprint(files))
    result = dict(static=static, status=static["status"])
    if static["status"] != "pass":
        return result
    pcb = static["physical"]
    if pcb["thresholds"] != list(contract.CUTS):
        return dict(result, status="fixed_decoder")
    cpu = contract.read(raw, deadline)
    result.update(controller=cpu, status=cpu["status"])
    if cpu["status"] != "pass":
        return result
    schedule = contract.timing(hold, cpu["timing"])
    data = dynamic.assess(
        "balanced", pcb["design"], static["extra_pf"], pcb["thresholds"], schedule
    )
    cases = [data["witnesses"][k] for k in ("error", "margin")]
    sim = switch.run(cases, root / "switch")
    need(switch.audit(cases, sim), "switch_receipt")
    return dict(result, measurement=data, simulation=sim, status=contract.decision(data, sim))


if __name__ == "__main__":
    serve(grade)
