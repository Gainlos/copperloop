"""Independent scoring of all final copper on the same refilled KiCad board."""

from copy import copy
from pathlib import Path

from sexpdata import dumps
from shapely import LineString

from ..board import read_board, refill
from ..real.dataset import error_counts
from ..routing.board import Route, editable
from ..routing.grade import evaluate, geometry, metrics, protected, score
from .engine import scenes, validate_order


def totals(per_net):
    return {
        k: round(sum(r["metrics"][k] for r in per_net.values()), 6)
        for k in ("length_mm", "via_count", "bends")
    }


class Verifier:
    def __init__(self, source: Path, group, reference):
        self.source = source
        self.group = group
        self.base = read_board(source)
        self.scenes = scenes(self.base, group)
        self.cases = [s.case for s in self.scenes.values()]
        self.fixed = protected(self.base, self.cases)
        self.reference = totals(
            {c.signal: dict(metrics=metrics(geometry(reference, c))) for c in self.cases}
        )

    def grade(self, root, drc):
        # Score actual tracks, never a router's list of successes or its conflict estimate.
        saved = {c.signal: geometry(root, c) for c in self.cases}
        obstacles = {
            n: [("track", LineString([a, b]).buffer(w / 2)) for _, a, b, w in copper["tracks"]]
            for n, copper in saved.items()
        }
        results = {}
        for name, copper in saved.items():
            scene = copy(self.scenes[name])
            peers = [g for other, items in obstacles.items() if other != name for g in items]
            scene.obstacles = [scene.obstacles[0] + peers]
            _, _, whole, spec, clear = evaluate(scene, copper)
            results[name] = dict(
                connected=whole,
                constraints=spec,
                clearance=clear,
                metrics=metrics(copper),
                copper=copper,
            )
        errors, missing = error_counts(drc)
        critical = sorted(
            {
                v["type"]
                for v in drc["violations"]
                if not v.get("excluded")
                and (
                    v["severity"] == "error"
                    or v["type"]
                    in ("track_dangling", "via_dangling", "shorting_items", "tracks_crossing")
                )
            }
        )
        count = sum(r["connected"] for r in results.values())
        ratio = count / len(results)
        checks = dict(
            connected=count == len(results) and missing == 0,
            design_rules=not critical and all(r["clearance"] for r in results.values()),
            task_constraints=all(r["constraints"] for r in results.values()),
            preserved=protected(root, self.cases) == self.fixed,
        )
        actual = totals(results)
        return dict(
            **score(checks, ratio, actual, self.reference),
            checks=checks,
            nets=results,
            connected=count,
            metrics=actual,
            errors=errors,
            unconnected=missing,
            violations=critical,
        )

    def measure(self, folder, proposal, previous):
        """Rebuild from the shared input, checking every retained net against its last proposal."""
        order = proposal["order"]
        validate_order(self.group.signals, order, previous)
        keep = {n for n in previous if n not in order}
        paths = proposal["paths"]
        if (
            set(proposal["kept"]) != keep
            or set(proposal["ripped"]) != set(previous) - keep
            or any(paths.get(n) != previous[n] for n in keep)
            or not set(paths) <= set(self.group.signals)
            or set(proposal["conflicts"]) != set(self.group.signals) - set(paths)
        ):
            raise ValueError("Invalid routing transition")
        board = self.base.copy()
        for name, path in paths.items():
            Route(paths=path).append_to(board, self.group.case(name))
        folder.mkdir(parents=True, exist_ok=False)
        dest = folder / "after.kicad_pcb"
        dest.write_text(dumps(board) + "\n", encoding="utf-8")
        report = refill(dest)
        grade = self.grade(read_board(dest), report)
        return {**proposal, "grade": grade}


def calibrate(folder, group, original, pristine):
    cases = [group.case(name) for name in group.signals]
    broken = [original[0], *(o for o in original[1:] if not any(editable(o, c) for c in cases))]
    source = folder / f"{group.id}.kicad_pcb"
    source.write_text(dumps(broken) + "\n", encoding="utf-8")
    report = refill(source)
    verifier = Verifier(source, group, original)
    before = verifier.grade(verifier.base, report)
    reference = verifier.grade(original, pristine)
    if (
        reference["score"] != 100
        or before["connected"]
        or before["score"]
        or error_counts(report) != (0, len(group.signals))
    ):
        raise ValueError(f"Unexpected reference or damaged board for {group.id}")
    return verifier, dict(reference=reference, broken=before)
