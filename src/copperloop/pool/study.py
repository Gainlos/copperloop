"""Two independent screens, with the original gate and a pre-assigned replication cohort."""

import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..intake import cohort, screen
from ..suite.pack import require
from . import catalog

SPLITS = ("dev", "holdout")


def policy(folder):
    first = folder.parent / "v38"
    cohort.verify(first)
    inputs = {name: digest((folder / name).read_bytes()) for name in ("PLAN.md", "sources.json")}
    inputs["catalog.py"] = digest(Path(catalog.__file__).read_bytes())
    require(canonical(inputs) == (folder / "source-plan.lock").read_bytes(), "source_plan_changed")
    return dict(
        schema="copperloop-replication-1",
        kicad=cohort.ENGINE,
        original=cohort.lock(first),
        original_measurements=digest((first / "results.lock").read_bytes()),
        inputs=inputs,
        files=digest((folder / "source-lock.json").read_bytes()),
        study=digest(Path(__file__).read_bytes()),
    )


def lock(folder):
    blob = canonical(policy(folder))
    require((folder / "protocol.json").read_bytes() == blob, "pool_changed")
    return digest(blob)


def roster(folder):
    records = parse((folder / "source-lock.json").read_bytes())
    sources = list(zip(catalog.collection(folder), records, strict=True))
    for row, record in sources:
        catalog.check_entry(record, row)
    return sources


def run(folder, cache, image, out):
    identity = lock(folder)
    sources = roster(folder)
    for row, source in sources:
        catalog.verify_cache(row, source, cache)
    image_id = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image], text=True
    ).strip()
    require(image_id.startswith("sha256:") and cohort.sha(image_id[7:]), "image")
    out.mkdir(exist_ok=False, parents=True)

    def one(pair):
        row, source = pair
        if "issue" in source:
            result = dict(id=row["id"], issue="sources")
        else:
            result = cohort.staged(image_id, cache, row, source)
        cohort.validate(row, result)
        (out / (row["id"] + ".json")).write_bytes(canonical(result))
        print(row["id"], result["issue"] or "measured", flush=True)
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(one, sources))
    require(identity == lock(folder), "protocol_drift")
    (out / "measurements.json").write_bytes(
        canonical(dict(policy=identity, image=image_id, rows=rows))
    )


def fingerprints(*samples):
    return {r["structure"]["circuit_sha256"] for r in samples if "structure" in r}


def classify(sources, first, second, previous):
    pairs = list(zip(sources, first, second, strict=True))
    known = Counter({key: 1 for key in previous})
    for (row, source), a, b in pairs:
        for measurement in (a, b):
            cohort.validate(row, measurement)
            if "issue" in source:
                require(measurement["issue"] == "sources", "missing_source_measurement")
        known.update(fingerprints(a, b))

    records = []
    for (row, source), a, b in pairs:
        blockers = sorted(set(screen.blockers(a)) | set(screen.blockers(b)))
        if any(known[key] > 1 for key in fingerprints(a, b)):
            blockers.append("duplicate")
        if a != b:
            blockers.append("replay")
        unresolved = bool(a["issue"] or b["issue"] or a != b)
        status = "unresolved" if unresolved else "blocked" if blockers else "structural"
        records.append(
            {k: row[k] for k in ("id", "family", "split")}
            | dict(
                acquisition=source.get("issue"),
                status=status,
                blockers=blockers,
                repeat=a == b,
                warnings={k: v["warning"] for k, v in a.get("violations", {}).items()},
                issues=[a["issue"], b["issue"]],
            )
        )
    return records


def summarize(records):
    def counts(rows):
        return {
            split: dict(Counter(r["status"] for r in rows if r["split"] == split))
            for split in SPLITS
        }

    families = {f: counts([r for r in records if r["family"] == f]) for f in catalog.FAMILIES}
    return dict(
        projects=len(records),
        counts=counts(records),
        families=families,
        structural_pairs=[
            f for f, c in families.items() if all(c[s].get("structural") for s in SPLITS)
        ],
        blockers=dict(Counter(reason for r in records for reason in r["blockers"])),
        records=records,
        admitted_tasks=0,
    )


def aggregate(folder, first, second):
    identity = lock(folder)
    require(
        all(
            set(data) == {"policy", "image", "rows"}
            and data["policy"] == identity
            and isinstance(data["rows"], list)
            for data in (first, second)
        )
        and first["image"] == second["image"]
        and first["image"].startswith("sha256:")
        and cohort.sha(first["image"][7:]),
        "execution_identity",
    )
    # Include even an unstable first-cohort observation from either replay.
    previous = set()
    for i in (1, 2):
        data = parse((folder.parent / "v38" / f"measurements-{i}.json").read_bytes())
        previous.update(fingerprints(*data["rows"]))
    return summarize(classify(roster(folder), first["rows"], second["rows"], previous))


def verify(folder):
    blobs = [(folder / f"measurements-{i}.json").read_bytes() for i in (1, 2)]
    require(
        (folder / "results.lock").read_bytes() == canonical(list(map(digest, blobs))),
        "measurement_changed",
    )
    report = aggregate(folder, *map(parse, blobs))
    require(canonical(report) == (folder / "summary.json").read_bytes(), "summary_changed")
    return report
