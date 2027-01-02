"""Freeze comparable, model-independent trial slots before opening any job."""

import json
import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter, ValidationError

from ..functional.grade import write_json
from ..suite import audit, pack, registry
from ..suite.pack import digest, require

PROTOCOL = "copperloop-repeated-receivers-1"
Label = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:+/-]{0,149}$")]
Alias = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,30}$")]


class Actor(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Label
    version: Label
    agent: Label
    kind: Literal["script", "model"]
    provider: Label | None
    model: Label | None
    api_protocol: Label | None
    reasoning_effort: Label | None


def read(path):
    def unique(pairs):
        require(len(pairs) == len(dict(pairs)), "Duplicate JSON key")
        return dict(pairs)

    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= 16_000_000,
        "Expected regular evidence file",
    )
    data = json.loads(path.read_bytes(), object_pairs_hook=unique)
    digest(data)  # rejects non-finite values
    return data


def participants(actors):
    try:
        parsed = TypeAdapter(dict[Alias, Actor]).validate_python(actors)
    except ValidationError:
        raise ValueError("Invalid actor declaration") from None
    require(
        2 <= len(parsed) <= 20 and len({digest(a) for a in actors.values()}) == len(parsed),
        "Need distinct actors",
    )
    for a in parsed.values():
        labels = [a.provider, a.model, a.api_protocol, a.reasoning_effort]
        require(
            all(bool(x) == (a.kind == "model") for x in labels),
            "Model metadata required only for models",
        )
        require(
            a.agent not in ("oracle", "nop") and a.name not in ("oracle", "nop"),
            "Control-only agent",
        )
        require(a.provider is None or "/" not in a.provider, "Provider must be a single segment")
    return actors


def slots(actors, repeats):
    keys = list(actors)
    return [
        dict(actor=actor, repeat=i + 1)
        for i in range(repeats)
        for actor in (keys if i % 2 == 0 else reversed(keys))
    ]


def manifest(actors, image, repeats, tags, created):
    tasks = registry.selected("receivers")
    participants(actors)
    require(type(repeats) is int and 3 <= repeats <= 50, "Choose 3 to 50 repeats")
    require(datetime.fromisoformat(created).tzinfo is not None, "Missing UTC offset")
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9_.-]+|@sha256:[a-f0-9]{64})", image),
        "Unpinned verifier",
    )
    require(
        tags.keys() == tasks.keys()
        and len(set(tags.values())) == len(tasks)
        and all(re.fullmatch("sha256:[a-f0-9]{64}", s) for s in tags.values()),
        "Task identities",
    )
    return dict(
        protocol=PROTOCOL,
        created_at=created,
        track="receivers",
        scope="development",
        harbor=audit.HARNESS,
        verifier_image=image,
        oracle=False,
        registry_sha256=digest(tasks),
        task_digests=tags,
        actors=actors,
        repeats=repeats,
        batches=slots(actors, repeats),
        limits=dict(
            submissions=1,
            timeout_sec=300,
            verifier_sec=180,
            cpus=2,
            memory_mb=2048,
            retries=0,
            concurrency=1,
        ),
        planned_trials=len(actors) * repeats * len(tasks),
    )


def locked(plan):
    expected = manifest(
        plan["actors"],
        plan["verifier_image"],
        plan["repeats"],
        plan["task_digests"],
        plan["created_at"],
    )
    require(digest(plan) == digest(expected), "Plan drift")
    return expected


def verify_inputs(bundle, image):
    pack.verify(bundle, image, track="receivers", oracle=False)
    return {name: audit.identity(bundle / name) for name in registry.selected("receivers")}


def create(bundle, image, actors, repeats, out):
    tags = verify_inputs(bundle, image)
    result = manifest(read(actors), image, repeats, tags, datetime.now(UTC).isoformat())
    require(not out.resolve().is_relative_to(bundle.resolve()), "Keep the bundle read-only")
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out, result)
    return result
