"""Only the public qualification runner may synthesize these controlled failures."""

from copy import deepcopy

from . import exporter
from .contract import JOBS, need

EXPECTED = {
    "original": "invalid_delivery",
    "participant": None,
    "alternate": "pass",
    "electrical": "electrical_failure",
    "open": "physical_failure",
}
EXTRA = {
    "CTL01-cc": dict(short="electrical_failure", outage="unresolved"),
    "PWR10-cc": dict(plane="physical_failure"),
    "CTL01-pull": dict(bill="invalid_delivery", rule="invalid_delivery"),
    "PWR05-pull": dict(library="invalid_delivery", schematic="invalid_delivery"),
}


def roster(job):
    return EXPECTED | EXTRA[job]


def variant(job, key, channels):
    proposal = deepcopy(channels)
    if key == "alternate":
        for cell in proposal:
            cell.update(series_k=220, shunt_k=820 if job.endswith("-cc") else 470)
    elif key == "electrical":
        if job.endswith("-cc"):
            proposal[0].update(series_k=220, shunt_k=820)
            proposal[1].update(series_k=220, shunt_k=1200)
        else:
            proposal[0].update(series_k=470, shunt_k=1000)
    elif key == "open":
        cell = proposal[0]
        if not cell["via"]:
            # The single existing back contact is J9.3 on PWR05. Detach the escape.
            cell["tap"] = [cell["tap"][0] + 2.0, cell["tap"][1] + 1.5]
        cell.update(via=False, stub=None)
    elif key == "short":
        for cell in proposal:
            cell.update(series_k=150, shunt_k=470)
    elif key == "plane":
        # First development contact. It passed DRC but changed the existing VBUS plane.
        proposal[0].update(
            origin=[110.159, 92.25, 0], sign=-1, tap=[108.909, 92.25], via=True, stub=None, bends=[]
        )
    else:
        need(key in {"participant", "outage"}, "unknown_case")
    return proposal


def artifacts(base, job, channels):
    need(job in JOBS, "unknown_task")
    results = {}
    for name in roster(job):
        if name == "original":
            results[name] = base.snapshot
            continue
        if name in ("rule", "bill", "library", "schematic"):
            files = results["participant"].copy()
            if name == "rule":
                files[base.paths["project"]] = b"{}\n"
            elif name == "bill":
                files[exporter.BOM] = files[exporter.BOM].replace(b",yes", b",no", 1)
            elif name == "library":
                path = next(p for p in files if p.endswith("CopperLoop.pretty/TP15.kicad_mod"))
                files[path] = files[path].replace(b"1.5 1.5", b"1.2 1.2", 1)
                need(files[path] != results["participant"][path], "test_pad_change")
            else:
                files[base.paths["schematic"]] = base.snapshot[base.paths["schematic"]]
        else:
            files = exporter.compile_files(base, job, variant(job, name, channels))
        results[name] = files
    return results
