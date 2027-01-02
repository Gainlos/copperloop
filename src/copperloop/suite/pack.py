"""Verify the participant context, host-side controls and separate verifier independently."""

import json
import re
from hashlib import sha256

from .. import harbor
from .registry import PROTOCOL, coverage, selected


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def inventory(folder):
    require(folder.is_dir() and not folder.is_symlink(), "Expected a real task directory")
    records = {}
    for p in sorted(folder.rglob("*")):
        k = p.relative_to(folder).as_posix()
        require(not p.is_symlink(), "Linked task entry")
        if p.is_dir():
            records[k + "/"] = "directory"
        else:
            s = p.stat()
            require(
                p.is_file() and s.st_nlink == 1 and s.st_size <= 64 * 1024 * 1024,
                "Unsupported task entry",
            )
            records[k] = sha256(p.read_bytes()).hexdigest()
    return records


def fingerprint(folder, row, image, *, oracle):
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9_.-]+|@sha256:[a-f0-9]{64})", image),
        "Verifier image",
    )
    records = inventory(folder)
    prefix = "environment/public/"
    public = {
        k[len(prefix) :]: v
        for k, v in records.items()
        if k.startswith(prefix) and not k.endswith("/")
    }
    for field in ("instruction.md", "requirements.json", *row["submission"]):
        require(field in public, "Missing participant input")
    meta = dict(
        track=row["track"],
        task=row["case"],
        verifier=image,
        oracle=oracle,
        artifacts=["/work/" + f for f in row["submission"]],
        public=public,
    )
    # A package cannot attest to its own contents. Validate the metadata, then exclude
    # the image tag and oracle switch from the common transport fingerprint.
    recorded = (folder / "bundle.json").read_bytes()
    require(recorded == (json.dumps(meta, indent=2) + "\n").encode(), "Bundle metadata")
    del records["bundle.json"]
    dockerfile = "tests/Dockerfile"
    first, _, rest = (folder / dockerfile).read_bytes().partition(b"\n")
    require(first == f"FROM {image}".encode(), "Unexpected verifier image")
    records[dockerfile] = sha256(rest).hexdigest()
    controls = {k: records.pop(k) for k in list(records) if k.startswith("solution/")}
    require(bool(controls) == oracle, "Private control boundary")
    for script in ["tests/test.sh"] + (["solution/solve.sh"] if oracle else []):
        require(bool((folder / script).stat().st_mode & 0o111), "Missing execution permission")
    if row["source_sha256"]:
        project = {k[8:]: v for k, v in public.items() if k.startswith("project/")}
        require(
            sha256(json.dumps(project, sort_keys=True).encode()).hexdigest()
            == row["source_sha256"],
            "Source project changed",
        )
    require(
        (folder / "instruction.md").read_bytes()
        == (folder / prefix / "instruction.md").read_bytes()
        + b"\nThe working directory is /work.\n",
        "Instructions differ",
    )
    return dict(
        participant_sha256=digest(
            {
                k: v
                for k, v in records.items()
                if k.startswith("environment/") or k == "instruction.md"
            }
        ),
        transport_sha256=digest(records),
        public_files=len(public),
        **({"control_sha256": digest(controls)} if oracle else {}),
    )


def verify(folder, image, *, track=None, oracle=False):
    tasks = selected(track)
    require(folder.is_dir() and not folder.is_symlink(), "Missing suite")
    require({p.name for p in folder.iterdir()} == tasks.keys(), "Unexpected task set")
    for name, row in tasks.items():
        observed = fingerprint(folder / name, row, image, oracle=oracle)
        for k, v in observed.items():
            require(v == row[k], f"{name} changed {k}")
    return dict(protocol=PROTOCOL, image=image, oracle=oracle, **coverage(tasks))


def build(root, out, image, *, track=None, oracle=False):
    tasks = selected(track)
    if out.resolve().is_relative_to(root.resolve()):
        raise ValueError("Keep the demos directory read-only")
    out.mkdir(exist_ok=False, parents=True)
    for name, row in tasks.items():
        harbor.bundle(row["track"], row["case"], root, image, out / name, oracle=oracle)
    return verify(out, image, track=track, oracle=oracle)
