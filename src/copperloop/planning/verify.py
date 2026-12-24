"""Rebuild recorded actions from the pinned input. Never execute instructions from a report."""

import json

from ..benchmark.metrics import result_row
from ..board import read_board
from ..real.dataset import prepare_clean
from ..real.edit import Edit, edit_board
from ..real.grading import grade_edit, measure_edit
from .geometry import Layout


def replay_evidence(path, suite, ids, root, cache, version):
    archive = json.loads(path.read_bytes())
    if not isinstance(archive, dict) or archive.get("dataset") != suite.version:
        raise ValueError("Expected open-pour-v1 summary")
    try:
        rows = archive["cases"]
        available = suite.select([row["id"] for row in rows])
        selected = suite.select(ids) if ids else available
        if not rows or any(c not in available for c in selected):
            raise ValueError("Missing case in replay file")
        results = []
        for case in selected:
            row = next(r for r in rows if r["id"] == case.id)
            task = case.task(single=archive["strategy"] == "single")
            if row["error"] or not 1 <= len(row["attempts"]) <= task.max_attempts:
                raise ValueError(
                    f"{case.id} has no complete run to replay. Select a completed --case."
                )
            folder = root / case.id
            folder.mkdir()
            prepare_clean(case.layout, folder, cache)
            source = folder / "before.kicad_pcb"
            layout = Layout(read_board(source))
            attempts = []
            for i, record in enumerate(row["attempts"], 1):
                plan = Edit(
                    action="local",
                    net="GND",
                    layer=record["layer"],
                    region=record["region"],
                    clearance_mm=record["clearance_mm"],
                )
                task.validate_preview(plan, attempts, layout)
                if i == 1:
                    drc = json.loads(source.with_suffix(".drc.json").read_bytes())
                    if grade_edit(source, source, plan, task, drc)["score"]:
                        raise ValueError("Unchanged input earned credit")
                dest = folder / f"trial-{i:02d}.kicad_pcb"
                edit_board(source, dest, plan)
                grade = measure_edit(dest, source, plan, task)
                attempts.append(
                    {
                        "plan": plan.model_dump(mode="json"),
                        "grade": grade,
                        "failed_checks": [k for k, v in grade["checks"].items() if not v],
                    }
                )
            measured = result_row(case, task.max_attempts, {"attempts": attempts, "usage": None})
            matches = measured == {**row, "usage": None}
            results.append({"id": case.id, "matches": matches, "measurements": attempts})
            print(case.id, "OK" if matches else "measurement mismatch", flush=True)
    except (KeyError, TypeError, StopIteration, AttributeError) as exc:
        raise ValueError("Invalid replay record") from exc
    evidence = root / "replay.json"
    evidence.write_text(
        json.dumps({"dataset": suite.version, "kicad": version, "cases": results}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Evidence: {evidence.as_uri()}")
    return int(not all(r["matches"] for r in results))
