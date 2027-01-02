"""Allowlist the three pinned development sources after checking both native intake passes."""

from ..blind.workorder import digest, parse
from ..filterbench.project import Project
from ..intake import fetch
from ..pool import catalog, runner, study
from .contract import need

COMMITS = {
    "CTL01": "ec15bb5796ee1dcb995fb23f2704d69947fa6d4e",
    "PWR05": "271456a8f8d27bff45cd065966ec7699299ea9f1",
    "PWR10": "3982cf2a60ee0099d491edc282c965f129fb9cea",
}


def references(parent):
    cohort = parent / "v39"
    runner.pinned(cohort)
    need(digest((cohort / "results.lock").read_bytes()) == runner.RESULTS, "intake_commit")
    admission = study.verify(cohort)
    records = {r["id"]: r for r in admission["records"]}
    first = {r["id"]: r for r in parse((cohort / "measurements-1.json").read_bytes())["rows"]}
    result = {}
    for row, material in study.roster(cohort):
        key = row["id"]
        if key not in COMMITS:
            continue
        status = records[key]
        need(
            row["split"] == status["split"] == "dev"
            and row["commit"] == COMMITS[key]
            and status["status"] == "structural"
            and status["repeat"]
            and not status["blockers"]
            and status["issues"] == [None, None]
            and row["license"] in ("CERN-OHL-P-2.0", "CERN-OHL-W-2.0")
            and any(f["path"] == row["license_path"] for f in material["files"]),
            "not_admitted",
        )
        result[key] = (row, material, first[key])
    need(result.keys() == COMMITS.keys(), "missing_sources")
    return result


def load(refs, key, cache, fetch_online=False):
    need(key in COMMITS, "source_scope")
    row, material, observed = refs[key]
    need(
        row["id"] == key and row["split"] == "dev" and row["commit"] == COMMITS[key],
        "unknown_source",
    )
    catalog.verify_cache(row, material, cache, online=fetch_online)
    files = {}
    for item in material["files"]:
        rel = item["path"]
        raw = (cache / key / rel).read_bytes()
        fetch._verify(raw, item)
        files[rel] = raw
    return Project({k: row[k] for k in ("pcb", "schematic", "project")}, files, observed)
