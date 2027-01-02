"""Compare whole native records. A bridge witness can explain order, never correctness."""

from copy import deepcopy
from itertools import product
from math import prod

from ..blind.workorder import canonical, digest, parse
from ..fieldwork import verification
from ..revisionlab import archive as earlier
from ..transferlab import originals
from ..transferlab.contract import need
from . import proof, study

POLICY = "75db2903f15e51e0fcabe2081a7fb4000e9bf84dcdda5d86236bf812bf49359c"
RESULTS = "9aa0feea28050e9b678f0038f0a3023c66576a75c2b37cc4add65f3ffa21e48c"


def pinned(folder):
    need(study.lock(folder) == POLICY, "proof_policy")
    return POLICY


def alternatives(packet):
    """Only reorder the whole pair. Keep multiplicity, text and every other digest fixed."""
    check = proof.audit(packet)
    sizes = [len(x["order"]) for x in packet["bridges"]]
    need(prod(n + 1 for n in sizes) <= 1024, "orientation_limit")
    variants = {}
    for counts in product(*(range(n + 1) for n in sizes)):
        rows = packet["exact"]["drc"].copy()
        for group, flips, count in zip(packet["bridges"], counts, sizes, strict=True):
            row = group["row"]
            rows.extend([digest(canonical(row))] * (count - flips))
            rows.extend([digest(canonical(dict(row, items=row["items"][::-1])))] * flips)
        key = digest(canonical(dict(packet["exact"], drc=sorted(rows))))
        need(key not in variants, "ambiguous_digest")
        variants[key] = list(counts)
    need(check["raw"] in variants and check["semantic"] in variants, "unsupported_pair")
    return variants


def histories(folder):
    def load(name):
        return [
            parse((folder.parent / name / (k + ".json")).read_bytes())
            for k in ("measurements", "repeat")
        ]

    return load("v51"), load("v52")


def references(key, past):
    layouts, repairs = past
    for frame in layouts:
        yield frame["grades"][key]["native"], None
    if key.endswith("/masked"):
        for frame in repairs:
            yield frame["grades"][frame["links"][key]], frame["scans"][key]


def matches(key, record, variants, past):
    answers = []
    for grade, scan in references(key, past):
        reference = deepcopy(grade)
        after = reference["physical"]["after"]
        raw = after["diagnostics"]
        after["diagnostics"] = record["physical"]["after"]["diagnostics"]
        answers.append(
            dict(
                kind="grade",
                digest=raw,
                matched=raw in variants and canonical(record) == canonical(reference),
            )
        )
        if scan is not None:
            answers.append(
                dict(
                    kind="scan",
                    digest=scan["evidence"],
                    matched=scan["evidence"] in variants
                    and scan["saved"] == after["saved"] == record["physical"]["after"]["saved"]
                    and scan["original"] == record["physical"]["before"]["saved"]
                    and canonical(scan["receipt"]) == canonical(record["receipt"]),
                )
            )
    return answers


def inspect(folder, data, prior, refs):
    initial = prior[0][0]
    need(
        set(data) == {"inputs", "rows"} and data["rows"].keys() == set(study.roster()),
        "bridge_roster",
    )
    expected = dict(
        policy=pinned(folder),
        cases=study.roster(),
        image=initial["inputs"]["image"],
        sources=initial["inputs"]["sources"],
    )
    need(canonical(expected) == canonical(data["inputs"]), "inputs")
    result = {}
    for key, item in data["rows"].items():
        job = key.split("/")[0]
        status = item["status"]
        need(item["submitted"] == initial["grades"][key]["native"]["submitted"], "submission")
        if status != "observed":
            need(status == "unresolved" and item["issue"], "worker")
            result[key] = dict(status="unresolved", issue=item["issue"])
            continue
        packet = item["packet"]
        record = dict(item["grade"], submitted=item["submitted"])
        detail = proof.audit(packet)
        after = record["physical"]["after"]
        need(
            detail["raw"] == after["diagnostics"]
            and detail["pairs"] <= after["types"].get("solder_mask_bridge", 0),
            "binding",
        )
        for group, hashes in packet["exact"].items():
            count = len(hashes) + (detail["pairs"] if group == "drc" else 0)
            need(count == sum(after["violations"][group].values()), "bucket_size")
        verification.verify_native(
            job,
            initial["decisions"][key],
            dict(native=record, status=record["status"]),
            refs,
            expected["sources"][job.split("-")[0]],
        )
        options = alternatives(packet)
        support = matches(key, record, options, prior)
        changed = deepcopy(record)
        changed["physical"]["after"]["diagnostics"] = detail["semantic"]
        result[key] = dict(
            detail,
            status=record["status"],
            normalized=digest(canonical(changed)),
            orientations=len(options),
            saved=after["saved"],
            historical=support,
            orientation=options[detail["raw"]],
        )
    return result


def compare(folder, first, second):
    earlier.load(folder.parent / "v52")
    refs = originals.references(folder.parent)
    past = histories(folder)
    a, b = [inspect(folder, frame, past, refs) for frame in (first, second)]
    rows = {}
    for k in study.roster():
        x, y = a[k], b[k]
        strict = canonical(first["rows"][k]) == canonical(second["rows"][k])
        equal = "normalized" in x and x["normalized"] == y.get("normalized")
        support = x.get("historical", [])
        linked = (
            equal
            and canonical(support) == canonical(y["historical"])
            and all(item["matched"] for item in support)
        )
        stable = linked and x["status"] == ("pass" if k.endswith("/full") else "physical_failure")
        changed = (
            sum(abs(p - q) for p, q in zip(x["orientation"], y["orientation"], strict=True))
            if equal
            else None
        )
        rows[k] = dict(
            strict=strict,
            equivalent=equal,
            linked=linked,
            confirmed=stable,
            changed_pairs=changed,
            first=x,
            repeat=y,
        )
    totals = dict(
        cases=len(rows),
        orders=len(rows) // 2,
        projects=len(first["inputs"]["sources"]),
        identical=sum(row["strict"] for row in rows.values()),
        equivalent=sum(row["equivalent"] for row in rows.values()),
        confirmed=sum(row["confirmed"] for row in rows.values()),
        changed_pairs=sum(row["changed_pairs"] or 0 for row in rows.values()),
        prior_records=sum(len(row["first"].get("historical", [])) for row in rows.values()),
        matched=sum(
            sum(q["matched"] for q in row["first"].get("historical", []))
            for row in rows.values()
            if row["linked"]
        ),
        pending=[key for key, row in rows.items() if not row["confirmed"]],
        model_calls=0,
        holdouts=0,
    )
    return dict(totals=totals, rows=rows)


def load(folder):
    data = {
        name: (folder / name).read_bytes()
        for name in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    manifest = (folder / "results.lock").read_bytes()
    need(
        digest(manifest) == RESULTS
        and canonical({k: digest(v) for k, v in data.items()}) == manifest,
        "archive_lock",
    )
    result = compare(folder, parse(data["measurements.json"]), parse(data["repeat.json"]))
    need(canonical(result) == data["summary.json"], "archive_summary")
    return result
