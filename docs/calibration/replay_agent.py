"""Re-run all recorded goal decisions against clean KiCad copies. No credentials needed."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.placement.calibration import load_public
from copperloop.placement.controller import submit_goal
from copperloop.placement.dataset import LIMIT, TradeGoal
from copperloop.placement.runner import result
from copperloop.real.sources import DEFAULT_CACHE

HERE = Path(__file__).resolve().parent


def replay(key, row, folder):
    doc = json.loads((HERE / "tasks" / f"{key}.json").read_bytes())
    folder.mkdir()
    problem = load_public(folder, DEFAULT_CACHE, doc)
    records = []
    if not 1 <= len(row["attempts"]) <= LIMIT or row["error"] or key != row["case"]:
        raise ValueError(f"Unexpected trial for {key}")
    for n, trial in enumerate(row["attempts"], 1):
        if records and records[-1]["passed"]:
            raise ValueError(f"Extra submission for {key}")
        goal = TradeGoal.model_validate(trial["goal"])
        actual = submit_goal(problem, folder / f"{n:02}", goal, records)
        for field in ("plan", "score", "passed", "checks", "goal"):
            if trial[field] != actual[field]:
                raise ValueError(f"{key} submission {n} changed {field}")
        records.append(actual)
    retained = result(key, "hybrid", records)
    if any(row[f] != retained[f] for f in ("mode", "score", "passed", "selected", "legal")):
        raise ValueError(f"Changed selection for {key}")
    return len(records)


if __name__ == "__main__":
    models = json.loads((HERE / "models.json").read_bytes())
    expected = {p.stem for p in (HERE / "tasks").glob("*.json") if not p.stem.startswith("X")}
    if set(models) != expected:
        raise ValueError("Expected one trial per certified generated task")
    root = workspace(Path("runs"))
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(replay, k, m, root / k) for k, m in models.items()]
        count = sum(job.result() for job in jobs)
    print(f"Matched {count} submissions across {len(models)} trials")
