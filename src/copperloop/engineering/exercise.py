"""Predeclared deterministic repairs. Close every draft before native scoring."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from ..blind.workorder import canonical, digest, parse
from ..replacement import assembly
from ..revision import core
from . import rail, review

DRAFTS = {
    "P01": ("unchanged", "undersized", "open", "complete"),
    "K01": ("unchanged", "reversed", "shortage", "complete"),
}
NEGATIVE = {"P01": "undersized", "K01": "reversed"}


def design_inputs(kit_dir, root):
    key, initial, req = review.kit(kit_dir)
    result = root / key
    result.mkdir()
    complete = result / "complete"
    start = monotonic()
    review.propose(kit_dir, complete)
    elapsed = round(monotonic() - start, 3)
    core._write_snapshot(result / "unchanged", review.patch(key, kit_dir, initial))
    if key == "P01":
        undersized = rail.route(req, "VIN", "330R", "100n")
        broken = parse((complete / "patch.json").read_bytes())
        broken["tracks"].pop()
        for label, patch in (("undersized", undersized), ("open", broken)):
            core._write_snapshot(result / label, {"patch.json": canonical(patch)})
    else:
        working, _ = assembly.read(complete)
        reverse = deepcopy(working)
        reverse["L02"][1] = (reverse["L02"][1] + 180) % 360
        scarce = working | {"L01": ["BX7", working["L01"][1]]}
        for label, choices in (("reversed", reverse), ("shortage", scarce)):
            (result / label).mkdir()
            assembly.write(result / label, choices)

    return elapsed


def contract():
    root = Path(__file__).parent
    files = [root / k for k in ("exercise.py", "led.py", "rail.py", "writer.py", "review.py")] + [
        Path(core.__file__)
    ]
    return dict(
        protocol="paired-public-change-1",
        kits=review.EXPORTS,
        sources={p.name: digest(p.read_bytes()) for p in files},
        drafts=DRAFTS,
        adverse=NEGATIVE,
    )


def arms():
    for key, names in DRAFTS.items():
        for name in names:
            yield key, name, "complete", "search"
        yield key, "complete", NEGATIVE[key], "safety"


def public_check(item):
    return dict(status=item["status"], issues=item["issues"], sha256=digest(canonical(item)))


def close(kits, out):
    core._fresh(out, (kits,))
    out.mkdir(parents=True)
    trials = []
    inputs = {}
    search_seconds = {}
    for key in DRAFTS:
        if review.kit(kits / key)[0] != key:
            raise ValueError("kit_mismatch")
        search_seconds[key] = design_inputs(kits / key, out)
    for key, name, action, policy in arms():
        kit = kits / key
        a, b = out / key / name, out / key / action
        start = monotonic()
        with TemporaryDirectory() as tmp:
            run = Path(tmp) / "review"
            first = review.review(kit, a, b)
            token = core.stage(first, run)["approval_sha256"]
            accepted = Path(tmp) / "export"
            receipt = core.decide(review.review(kit, a, b), run, accepted, approval=token)
            adopted = receipt["status"] == "adopted"
            if receipt["status"] not in {"blocked", "adopted"}:
                raise ValueError("unexpected_decision")
            if review.files(accepted) != (first.candidate if adopted else first.original):
                raise ValueError("wrong_export")
            elapsed = round(monotonic() - start, 3)
            rollback = None
            if adopted:
                restoring = monotonic()
                restored = Path(tmp) / "restored"
                core.revert(run, restored, approval=token)
                rollback = round(monotonic() - restoring, 3)
                if review.files(restored) != first.original:
                    raise ValueError("restore_mismatch")
            for label, path, bundle, checks in (
                (name, a, first.original, first.before),
                (action, b, first.candidate, first.after),
            ):
                data = review.files(path)
                if any(bundle[k] != v for k, v in data.items()):
                    raise ValueError("changed_submission")
                entry = dict(
                    input_sha256=review.fingerprint(data),
                    project_sha256=review.fingerprint(bundle),
                    check=public_check(checks),
                )
                if inputs.setdefault(f"{key}/{label}", entry) != entry:
                    raise ValueError("unstable_check")
            trials.append(
                dict(
                    task=key,
                    draft=name,
                    candidate=action,
                    policy=policy,
                    outcome=receipt["status"],
                    export_sha256=receipt["export_sha256"],
                    rolled_back=adopted,
                    review_seconds=elapsed,
                    rollback_seconds=rollback,
                )
            )
    completed = dict(plan=contract(), inputs=inputs, trials=trials, search_seconds=search_seconds)
    core._write_record(out / "closure.json", completed)
    return completed
