"""Run the legacy physical and electrical gates before adding the instrument."""

from ..blind.workorder import canonical, digest
from ..transferlab import native
from ..transferlab.contract import need
from . import analytic, instrument


def trials(analysis):
    return [analysis["witnesses"][k] for k in ("error", "kick")]


def grade(cfg, root):
    job = cfg["job"]
    conditions = cfg["mode"]
    need(type(conditions) is dict and 0 < len(conditions) <= 16, "fixture_count")
    old = native.grade(dict(cfg, mode="grade"), root)
    report = dict(board=old, loads={}, submitted=cfg["submitted"])
    if old["status"] != "pass":
        return report
    channels = old["physical"]["channels"]
    kind = job.split("-")[1]
    for key, scenario in conditions.items():
        need(
            scenario["job"] == job
            and key == digest(canonical(dict(channels=channels, **scenario)))[:16],
            "instrument_binding",
        )
        channel = channels[scenario["active"]]
        analysis = analytic.assess(kind, channel, scenario["schedule"])
        cases = trials(analysis)
        check = instrument.run(cases, root / key)
        need(instrument.audit(cases, check), "instrument_evidence")
        report["loads"][key] = dict(fixture=scenario, analysis=analysis, check=check)
    return report


if __name__ == "__main__":
    native.serve(grade)
