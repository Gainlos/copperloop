"""Full public catalogue calibration. Case numbers enumerate designs, never agents."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .analysis import enumerate_options
from .fixture import render
from .grade import engines, grade, write_json
from .spec import PROTOCOL, TASKS


def manifest():
    return [
        dict(
            id=f"{t.key}-{i:04}",
            task=t.key,
            choices=choices,
            sha256=sha256(render(t, choices)).hexdigest(),
        )
        for t in TASKS.values()
        for i, choices in enumerate(enumerate_options(t), 1)
    ]


def identities():
    return {
        f"{name}.py": sha256(Path(__file__).with_name(f"{name}.py").read_bytes()).hexdigest()
        for name in ("spec", "fixture", "spice", "grade", "analysis", "census")
    }


def run(out: Path, workers=1):
    if not 1 <= workers <= 4:
        raise ValueError("Choose 1–4 concurrent native runs")
    versions = engines()
    cases = manifest()
    out.mkdir(parents=True, exist_ok=False)
    write_json(
        out / "plan.json", dict(protocol=PROTOCOL, engines=versions, code=identities(), cases=cases)
    )

    def verify(row):
        task = TASKS[row["task"]]
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.kicad_pcb"
            source.write_bytes(render(task, row["choices"]))
            start = time.monotonic()
            report = grade(task, source, out / "cases" / row["id"], versions=versions)
            return dict(
                id=row["id"], elapsed_s=round(time.monotonic() - start, 6), status=report["status"]
            )

    with (
        ThreadPoolExecutor(max_workers=workers) as pool,
        (out / "progress.jsonl").open("x", encoding="utf8") as f,
    ):
        for index, row in enumerate(pool.map(verify, cases), 1):
            print(json.dumps(row), file=f, flush=True)
            if index % 25 == 0 or index == len(cases) or row["status"] == "runtime_error":
                print(index, "/", len(cases), row["id"], row["status"], flush=True)
