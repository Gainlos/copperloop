"""Two-call public fixture check. No vault access and no automatic retries."""

import time

from ..blind import baselines, kit
from ..blind.participant import preview
from ..blind.workorder import DEV, canonical, digest, parse
from . import protocol as spec
from .session import play


def write(path, obj):
    with path.open("xb") as f:
        f.write(canonical(obj))


def freeze(lock, out):
    plan = spec.contract(lock)
    write(out, plan)
    return spec.ensure(out, lock)


def admitted(row):
    expected = baselines.choose(DEV, "fixed")
    events = row["events"]
    return (
        row["status"] == "delivered"
        and [e["action"] for e in events] == ["preview_design", "submit_design"]
        and all(
            e["http"] == 200
            and e["stop"] == "tool_use"
            and e["design_sha256"] == digest(canonical(expected))
            and e["tokens"]
            and e["tokens"][1] <= e["limit"]
            for e in events
        )
        and events[0]["feedback_sha256"] == digest(canonical(preview(DEV, expected)))
    )


async def probe(plan, lock, out, *, live):
    if not live:
        raise ValueError("probe requires explicit --live")
    h = spec.ensure(plan, lock)
    spec.check_provider()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    write(out / "plan.json", parse(plan.read_bytes()))
    rows = []
    for i, cfg in enumerate(spec.configs()):
        folder = out / f"m{i}"
        folder.mkdir()
        row = await play(DEV, cfg, folder, probe=True)
        row.update(cfg)
        write(folder / "trial.json", row)
        rows.append(row)
        print(
            cfg["model"],
            row["status"],
            row["reason"],
            [(e["http"], e["stop"], e["action"]) for e in row["events"]],
            flush=True,
        )
        if any(e["http"] in (401, 403, 429) for e in row["events"]):
            break
    ok = len(rows) == len(spec.MODELS) and all(map(admitted, rows))
    write(out / "receipt.json", dict(plan=h, passed=ok, finished=time.time(), trials=rows))
    return ok


def verify(root, plan, lock):
    receipt = parse((root / "receipt.json").read_bytes())
    if not (
        spec.ensure(plan, lock) == receipt["plan"] == digest((root / "plan.json").read_bytes())
        and receipt["passed"] is True
        and 0 <= time.time() - receipt["finished"] <= 3600
        and len(receipt["trials"]) == len(spec.MODELS)
    ):
        raise ValueError("missing_or_expired_probe")
    expected = kit.artifacts(DEV["id"], canonical(baselines.choose(DEV, "fixed")))
    for i, (cfg, row) in enumerate(zip(spec.configs(), receipt["trials"], strict=True)):
        folder = root / f"m{i}"
        if (
            not admitted(row)
            or row != parse((folder / "trial.json").read_bytes())
            or any(row[k] != v for k, v in cfg.items())
            or any((folder / "delivery" / k).read_bytes() != v for k, v in expected.items())
        ):
            raise ValueError("probe_integrity")
    return receipt
