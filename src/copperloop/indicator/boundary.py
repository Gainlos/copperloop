"""An exact-decimal acceptance study with fresh physical checks on unchanged submissions."""

import json
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from ..functional.fixture import InvalidArtifact
from ..functional.grade import write_json
from ..suite.pack import require
from . import patch
from .spec import ORDERS

PROTOCOL = "copperloop-indicator-grid-1"


def examples(drawings):
    for key in ORDERS:
        data = drawings[key]
        yield key, "original", deepcopy(data), True
        for index, line in enumerate(data["paths"]):
            a, b = line[:2]
            require(
                sum(x != y for x, y in zip(a, b, strict=True)) == 1, "Orthogonal drawing required"
            )
            for nm in (9999, 10000, 10001):
                point = [
                    float(Decimal(str(x)) + ((y > x) - (y < x)) * Decimal(nm) / 1_000_000)
                    for x, y in zip(a, b, strict=True)
                ]
                proposal = deepcopy(data)
                proposal["paths"][index].insert(1, point)
                yield key, f"path{index + 1}-{nm}", proposal, nm >= 10000


def verdict(path):
    try:
        patch.read(path)
        return "valid"
    except InvalidArtifact as exc:
        return str(exc)


def freeze(drawings, out):
    out.mkdir(exist_ok=False, parents=True)
    rows = []
    for key, tag, data, valid in examples(drawings):
        folder = out / key / tag
        folder.mkdir(parents=True)
        path = folder / "patch.json"
        write_json(path, data)
        rows.append(
            dict(
                task=key,
                example=tag,
                allowed=valid,
                initial=verdict(path),
                submitted_sha256=sha256(path.read_bytes()).hexdigest(),
            )
        )
    initial = dict(
        protocol=PROTOCOL,
        validator_sha256=sha256(Path(patch.__file__).read_bytes()).hexdigest(),
        records=rows,
    )
    write_json(out / "initial.json", initial)
    return initial


def run(initial, out, demos):
    from ..functional.grade import engines
    from . import grade, physical

    data = json.loads((initial / "initial.json").read_bytes())
    versions = engines()
    out.mkdir(parents=True, exist_ok=False)
    (out / "initial.json").write_bytes((initial / "initial.json").read_bytes())
    prepared = {}
    for row in data["records"]:
        key, tag = row["task"], row["example"]
        order = ORDERS[key]
        if key not in prepared:
            (out / key).mkdir()
            prepared[key] = physical.start(order, demos, out / key / "pristine")
        dest = out / key / tag
        dest.mkdir()
        source = dest / "patch.json"
        source.write_bytes((initial / key / tag / "patch.json").read_bytes())
        require(sha256(source.read_bytes()).hexdigest() == row["submitted_sha256"], "changed file")
        r = grade.evaluate(
            order, demos, source, dest / "evidence", versions=versions, prepared=prepared[key]
        )
        print(key, tag, row["initial"], r["status"], r.get("reason", ""), flush=True)


INITIAL = "52f734f043c44c249a9fc16ccb93e8b67c4460c6371c169329ca5c61f5f3b0d4"


def original(path):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == INITIAL, "Changed original verdicts")
    return json.loads(data)


def suite():
    from ..replacement.spec import BASES

    return examples({k: v["patch"] for k, v in BASES.items()})


def reproduce(path, demos, out):
    from tempfile import TemporaryDirectory

    data = original(path)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "initial.json").write_bytes(path.read_bytes())
        for (key, tag, proposal, _), _row in zip(suite(), data["records"], strict=True):
            folder = root / key / tag
            folder.mkdir(parents=True)
            write_json(folder / "patch.json", proposal)
        run(root, out, demos)


def summarize(initial, observations):
    from ..suite.pack import digest
    from . import audit

    rows = []
    originals = {}
    for expected, entry, result in zip(suite(), initial["records"], observations, strict=True):
        key, tag, proposal, allowed = expected
        submitted = sha256((json.dumps(proposal, indent=2) + "\n").encode()).hexdigest()
        require(
            key == entry["task"]
            and tag == entry["example"]
            and allowed is entry["allowed"]
            and result["submitted_sha256"] == entry["submitted_sha256"] == submitted,
            "Unmatched submission",
        )
        try:
            patch.validate(proposal)
            current = "valid"
        except InvalidArtifact as exc:
            current = str(exc)
        require(result["current"] == current, "Stale validation")
        native = result.get("native")
        row = dict(**entry, current=current, native_status=result["native_status"], probes=0)
        if native is not None:
            require(native["patch"] == proposal and current == "valid", "Changed geometry")
            point = audit.score(ORDERS[key], tag, native)
            require(point["status"] == row["native_status"], "Stale physical result")
            row["probes"] = point["measurements"]
            row["board_sha256"] = native["physical"]["saved_sha256"]
            row["same_currents"] = native["values"] == originals.setdefault(key, native["values"])
            row["accepted"] = bool(
                allowed and point["passed"] and point["agreement"] and row["same_currents"]
            )
        else:
            row["accepted"] = (
                not allowed
                and current == "direction"
                and row["native_status"] == "invalid_artifact"
            )
        rows.append(row)

    def compare(field):
        return dict(
            false_rejects=sum(t["allowed"] and t[field] != "valid" for t in rows),
            false_accepts=sum(not t["allowed"] and t[field] == "valid" for t in rows),
        )

    return dict(
        protocol=PROTOCOL,
        models=0,
        projects=len(ORDERS),
        submissions=len(rows),
        original_sha256=INITIAL,
        evidence_sha256=digest(observations),
        allowed=sum(t["allowed"] for t in rows),
        prior=compare("initial"),
        revised=compare("current"),
        native_passes=sum(t["native_status"] == "pass" for t in rows),
        probes=sum(t["probes"] for t in rows),
        accepted=all(t["accepted"] for t in rows),
        trials=rows,
    )


def review(archive, out):
    from ..design.grade import hashes
    from ..suite.audit import read
    from . import audit, layout, physical

    require(not out.resolve().is_relative_to(archive.resolve()), "Use separate output")
    initial = original(archive / "initial.json")
    observations = []
    prepared = {}
    for entry in initial["records"]:
        key = entry["task"]
        order = ORDERS[key]
        root = archive / key
        folder = root / entry["example"]
        path = folder / "patch.json"
        result = dict(submitted_sha256=sha256(path.read_bytes()).hexdigest(), current=verdict(path))
        evidence = folder / "evidence"
        record = read(evidence / "grade.json")
        result["native_status"] = record["status"]
        if result["current"] != "valid":
            require(
                record["status"] == "invalid_artifact"
                and record["reason"] == result["current"]
                and record["passed"] is False
                and hashes(evidence) == record["artifacts"] == {},
                "Invalid input admitted",
            )
        elif record["status"] != "runtime_error":
            if key not in prepared:
                board = root / "pristine" / order.project.source["source"]["board"].split("/", 1)[1]
                prepared[key] = (physical.baseline(order, board), layout.scene(board))
            result["native"] = audit._intake(folder, order, read(path), *prepared[key])
        observations.append(result)
    result = summarize(initial, observations)
    out.mkdir(parents=True, exist_ok=False)
    (out / "initial.json").write_bytes((archive / "initial.json").read_bytes())
    write_json(out / "evidence.json", observations)
    write_json(out / "summary.json", result)
    return result


def check(folder):
    from ..suite.audit import read
    from ..suite.pack import digest

    outcome = summarize(original(folder / "initial.json"), read(folder / "evidence.json"))
    require(digest(outcome) == digest(read(folder / "summary.json")), "Changed boundary summary")
    return outcome
