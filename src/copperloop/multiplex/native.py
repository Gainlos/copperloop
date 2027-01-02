"""Controlled carrier qualification in the native-engine sandbox."""

from pathlib import Path

from ..blind.workorder import canonical
from ..engineering import review
from ..filterbench.project import Project
from ..transferlab.contract import need
from ..transferlab.native import serve
from . import carrier, inspection, layout, limits, nodal, screen, spice


def emit(design, site, cuts):
    raw = canonical(dict(thresholds=cuts))
    inspection.thresholds(raw)
    return layout.files(design, site) | {inspection.SETTINGS: raw}


def source():
    return Project(layout.PATHS, carrier.files(), {})


def load(profile, version, site):
    limits.fixture(profile)
    need(version in ("A", "B") and (version == "A" or profile == "balanced"), "fixture")
    need(type(site) is int and site in range(1, 11), "station")
    return site + (40 if version == "B" else 0)


def gaps(profile, bounds, cuts):
    case = limits.fixture(profile)
    padding = case.adc_error + case.residual + case.decoded_gap / 2
    bands = [bounds["steady"][k] for k in limits.ORDER]
    return [
        round(min(threshold - a[1], b[0] - threshold) - padding, 12)
        for a, b, threshold in zip(bands[:-1], bands[1:], cuts, strict=True)
    ]


def decision(measurement, simulation, margins):
    if simulation["status"] != "confirmed" or measurement["status"] == "unresolved":
        return "unresolved"
    if measurement["status"] == "failed":
        return "electrical_failure"
    return "decoder_failure" if min(margins) < 0 else "pass"


def grade(cfg, root):
    base = source()
    files = review.files(Path("/delivery"))
    profile, version = cfg["job"].split("/")
    need(
        cfg["mode"] == "controlled"
        and cfg["paths"] == layout.PATHS
        and base.snapshot == review.files(Path("/pristine"))
        and cfg["source"] == base.source()
        and cfg["submitted"] == review.fingerprint(files),
        "input_identity",
    )
    pcb = inspection.inspect(base, files, root)
    result = dict(physical=pcb)
    if not all(pcb["checks"].values()):
        return dict(result, status="physical_failure")
    design = pcb["design"]
    extra = load(profile, version, pcb["site"])
    measurement = screen.assess(profile, design, extra)
    requests = nodal.spice_cases(profile, design, extra)
    simulation = spice.run(requests, root / "spice")
    need(spice.audit(requests, simulation), "simulation_record")
    margins = gaps(profile, measurement["bounds"], pcb["thresholds"])
    return dict(
        result,
        measurement=measurement,
        requests=requests,
        simulation=simulation,
        decoder_margins=margins,
        extra_pf=extra,
        status=decision(measurement, simulation, margins),
    )


if __name__ == "__main__":
    serve(grade)
