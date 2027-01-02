"""Public fixture only. Test large max_tokens with a short, known native submission."""

import asyncio
from pathlib import Path

from ..blind import baselines
from ..blind.participant import Design
from ..blind.workorder import DEV, canonical, digest
from ..blind_study import protocol as prior
from ..blind_study.admission import write
from ..blind_study.session import send, token_pair

CAPS = (20000, 40000, 80000)
SHARED = (401, 403, 429)
PROMPT = (
    "Public tool check. Call submit_design once using the supplied T00 fixture unchanged. "
    "Pass the four top-level fields directly. Do not preview or explain."
)
FIXTURE = baselines.choose(DEV, "fixed")


def settings():
    return dict(
        models=prior.configs(),
        caps=list(CAPS),
        seconds=120,
        task="T00",
        fixture=digest(canonical(FIXTURE)),
        tool_schema=digest(canonical(prior.tools())),
        system=PROMPT,
        retries=0,
        tool_choice="auto",
        concurrency=2,
        implementation=digest(Path(__file__).read_bytes()),
    )


async def check(model, cap, request):
    payload = dict(
        model=model["model"],
        system=PROMPT,
        tools=prior.tools(),
        tool_choice={"type": "auto"},
        messages=[dict(role="user", content=canonical(FIXTURE).decode())],
        max_tokens=cap,
    )
    row = dict(model=model["model"], cap=cap, http=None, tokens=None, submitted=None)
    try:
        async with asyncio.timeout(120):
            code, data = await request(model, payload, 120)
        row["http"] = code
        row["tokens"] = token_pair(data)
        if code != 200:
            row["hints"] = data.get("hints", [])
        else:
            calls = [b for b in data["content"] if b["type"] == "tool_use"]
            if (
                len(calls) == 1
                and calls[0]["name"] == "submit_design"
                and data["stop_reason"] == "tool_use"
            ):
                row["submitted"] = digest(
                    canonical(Design.model_validate(calls[0]["input"]).model_dump())
                )
    except Exception:
        row["error"] = "probe_error"
    return row


def admitted(row):
    return bool(
        row["http"] == 200
        and row["submitted"] == digest(canonical(FIXTURE))
        and row["tokens"]
        and row["tokens"][1] <= row["cap"]
    )


async def run(out, *, live, request=send):
    if not live:
        raise ValueError("Explicit --live required")
    prior.check_provider()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    write(out / "settings.json", settings())
    rows = []
    models = prior.configs()
    for cap in CAPS:
        for i in (0, 2):
            batch = await asyncio.gather(*(check(m, cap, request) for m in models[i : i + 2]))
            for r in batch:
                write(out / f"probe-{len(rows):02d}.json", r)
                rows.append(r)
                print(r["model"], cap, r["http"], r.get("hints"), admitted(r), flush=True)
            if any(r["http"] in SHARED for r in batch):
                break
        if any(r["http"] in SHARED for r in rows):
            break
    write(out / "admission.json", dict(settings=settings(), trials=rows))
