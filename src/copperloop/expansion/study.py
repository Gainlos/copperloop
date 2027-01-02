"""Fixed ordinal IDs for a complete catalogue trial and smaller matched controls."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product

from ..functional.grade import engines, write_json
from ..suite.pack import digest
from . import controls, grade, model, physical, spec


def population():
    return {
        f"{idx:04d}": controls.route(*params)
        for idx, params in enumerate(product(spec.TAPS, spec.STOCK_R, spec.STOCK_C), 1)
    }


def selected():
    options = [r for r in model.enumerate_pairs() if r["available"]]
    nominal = max(options, key=lambda r: r["nominal"])
    valid = sorted((r for r in options if r["worst"] >= 0), key=lambda r: (-r["worst"], r["cost"]))
    best = valid[0]
    alternate = next(
        r
        for r in valid
        if r["resistor"] != best["resistor"] and r["capacitor"] != best["capacitor"]
    )
    isolated = max(options, key=lambda r: r["groups"]["vaux"])

    def convert(r, **kw):
        return controls.route(r["tap"], r["resistor"], r["capacitor"], **kw)

    primary = convert(best)
    gap = deepcopy(primary)
    gap["tracks"].pop(0)
    return dict(
        unchanged={},
        isolated=convert(isolated),
        nominal=convert(nominal),
        joint=primary,
        alternate=convert(alternate, x=20, y=32),
        tap_out=convert(dict(best, tap="OUT")),
        tap_a=convert(dict(best, tap="A")),
        gap=gap,
        shortage=controls.route("VIN", "820R", "4.7u"),
        fault=controls.route("VIN", "620R", "1.5u"),
    )


def plan(proposals, versions):
    return dict(
        protocol=spec.PROTOCOL,
        task=spec.KEY,
        models=0,
        submissions=1,
        requirements_sha256=digest(spec.public()),
        engines=versions,
        cases=[dict(id=k, patch_sha256=digest(p)) for k, p in proposals.items()],
    )


def run(out, workers, *, census):
    versions = engines()
    cases = population() if census else selected()
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "plan.json", plan(cases, versions))
    before = physical.original(out / "before")

    def one(entry):
        key, patch = entry
        folder = out / key
        folder.mkdir()
        path = folder / "patch.json"
        write_json(path, patch)
        r = grade.evaluate(path, folder / "evidence", before=before, versions=versions)
        return dict(id=key, status=r["status"], passed=r["passed"], reason=r.get("reason"))

    failures = 0
    with (
        ThreadPoolExecutor(max_workers=workers) as pool,
        (out / "progress.jsonl").open("x", encoding="utf8") as f,
    ):
        for row in pool.map(one, cases.items()):
            failures += row["passed"] is None
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(row["id"], row["status"], row["reason"] or "", flush=True)
    return 2 if failures else 0
