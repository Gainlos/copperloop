"""Verify the public PCBA-Bench snapshot without executing any task or extracting files."""

import argparse
import csv
import hashlib
import io
import json
import re
import stat
import tomllib
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

CACHE = Path("runs/v113/pcba")
DATASET = "hhhhhhejia/PCBA-Bench"
REVISION = "fbccbf2c5963aa622b4497722a574a8c49b25cec"
MANIFEST = "e73a81cfcd8bee09354e2980db0b8ca952dfb18c8112f9aa5e64cac28a5bcbb1"
PILOTS = ("ht-fer-v0.2-change", "dw-hub-v2.0-upgrade", "ac-mx-v1-design")
USER = "65532:65532"
BASE = "ghcr.io/xiaomaotou147/dw-air-toolchain@sha256:"
IMAGES = (
    BASE + "1445cef19b926fc815aedfa6611461cb812a33f371a4feba9b23dc1d778a4859",
    BASE + "b6a10f22a60d6458e8ae1635dc8406468df75e7446f7efcbc073c64d9aa7883e",
    "ghcr.io/xiaomaotou147/rf-dock-toolchain@sha256:"
    "efaf83b9d0fc8dd953f883db7803a6beaf66ed462fc1b4ce1d65507404bfe485",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_rows(manifest: bytes, meta: dict) -> list[dict]:
    require(digest(manifest) == MANIFEST, "manifest hash mismatch")
    require(meta["id"] == DATASET and meta["sha"] == REVISION, "wrong dataset or revision")
    rows = list(csv.DictReader(io.StringIO(manifest.decode("ascii"))))
    blobs = [s for s in meta["siblings"] if s["rfilename"].endswith(".zip")]
    lookup = {s["rfilename"]: s for s in blobs}
    require(len(rows) == len(blobs) == len(lookup) == 10, "unexpected snapshot size")
    for row in rows:
        name = row["file"]
        require(bool(re.fullmatch(r"tasks/[a-z0-9.-]+\.zip", name)), "invalid archive name")
        require(name in lookup, "missing or duplicate archive")
        item = lookup.pop(name)
        require(
            item["size"] == item["lfs"]["size"] == int(row["bytes"])
            and item["lfs"]["sha256"] == row["sha256"],
            "manifest and Hugging Face LFS metadata disagree",
        )
    return rows


def check_entries(archive: zipfile.ZipFile, task: str) -> None:
    """Accept only regular files beneath the task root. No unpacking to host paths."""
    files, directories = set(), set()
    entries = archive.infolist()
    require(0 < len(entries) <= 1024, "unexpected member count")
    require(sum(e.file_size for e in entries) <= 64 * 1024**2, "oversized task")
    for entry in entries:
        name = entry.orig_filename
        root, *parts = name.split("/")
        require(
            root == task
            and parts
            and not any(p in ("", ".", "..") for p in parts)
            and not any(c in "\\:\x00" or ord(c) < 32 for c in name)
            and name == entry.filename,
            "unsafe task member path",
        )
        require(
            stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
            and not entry.is_dir()
            and not entry.flag_bits & 1,
            "non-regular or encrypted task member",
        )
        key = unicodedata.normalize("NFC", name).casefold()
        parents = {key[:n] for n, c in enumerate(key) if c == "/"}
        require(
            key not in files and key not in directories and not parents & files,
            "colliding task member paths",
        )
        files.add(key)
        directories.update(parents)
    required = (
        "task.toml",
        "instruction.md",
        "environment/Dockerfile",
        "tests/test.sh",
        "solution/solve.sh",
    )
    require(all(f"{task}/{name}" in archive.NameToInfo for name in required), "missing entry point")


def task_details(archive: zipfile.ZipFile, task: str) -> dict:
    config = tomllib.loads(archive.read(f"{task}/task.toml").decode())
    env = config["environment"]
    agent, verifier = config["agent"], config["verifier"]
    steps = config.get("steps", [])
    output = "/app/output" if task == "rf-dock-v0.1-design" else "/app/submission"
    require(
        config["schema_version"] == "1.4"
        and config["artifacts"] == [output]
        and config.get("multi_step_reward_strategy", "final") == "final"
        and env["network_mode"] == "no-network"
        and env.get("workdir", "/app") == "/app",
        "unexpected task contract",
    )
    for step in [{}] + steps:
        for role in ("agent", "verifier"):
            settings = config[role] | step.get(role, {})
            require(
                settings.get("network_mode", env["network_mode"]) == "no-network", "network access"
            )
            if role == "agent":
                users = (USER,) if task in PILOTS else (USER, "solver", "designer")
                require(settings["user"] in users, "agent must be non-root")
            else:
                require(settings["environment_mode"] == "separate", "verifier not isolated")
    dockerfile = archive.read(f"{task}/environment/Dockerfile")
    first_line = dockerfile.splitlines()[0].decode()
    image = first_line.removeprefix("FROM ")
    require(first_line == f"FROM {image}" and image in IMAGES, "unexpected task base")
    # Search executable source for environment requirements only. Do not export source text.
    markers = set()
    for entry in archive.namelist():
        if "/tests/" in entry and entry.endswith((".py", ".c", ".h", ".cpp", ".rs", ".sh")):
            data = archive.read(entry).lower()
            markers.update(
                word for word in ("landlock", "seccomp", "prctl") if word.encode() in data
            )
    return {
        "schema": config["schema_version"],
        "platform": "linux/amd64",
        "sandbox_markers": sorted(markers),
        "storage_mb": env["storage_mb"],
        "base": image,
        "dockerfile_sha256": digest(dockerfile),
        "steps": [step["name"] for step in steps],
        "network": env["network_mode"],
        "agent_user": agent["user"],
        "verifier_user": verifier["user"],
        "verifier_mode": verifier["environment_mode"],
        "artifacts": config["artifacts"],
        "cpus": env["cpus"],
        "memory_mb": env["memory_mb"],
        "agent_seconds": int(agent["timeout_sec"]),
        "verifier_seconds": int(verifier["timeout_sec"]),
        "build_seconds": int(env["build_timeout_sec"]),
    }


def snapshot_file(name: str, route: str, limit: int, fetch: bool, sha: str | None = None) -> bytes:
    require(
        name in ("meta.json", "manifest.csv")
        or bool(re.fullmatch(r"tasks/[a-z0-9.-]+[.]zip", name)),
        "unsafe cache path",
    )
    path = CACHE / name
    require(not any(p.is_symlink() for p in (path, *path.parents)), "unexpected symlink in cache")
    cached = path.exists()
    if cached:
        require(path.is_file() and path.stat().st_size <= limit, "invalid cache entry")
        data = path.read_bytes()
    else:
        require(fetch, f"missing {name}, run with --fetch to populate the public cache")
        try:
            with urllib.request.urlopen(f"https://huggingface.co/{route}", timeout=90) as response:
                data = response.read(limit + 1)
        except OSError as exc:
            raise ValueError(f"download failed for {name} ({type(exc).__name__})") from None
    require(
        len(data) <= limit and (sha is None or digest(data) == sha), f"bad size/hash for {name}"
    )
    if not cached:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    return data


def task_bytes(row: dict, fetch: bool = False) -> bytes:
    name = row["file"]
    return snapshot_file(
        name,
        f"datasets/{DATASET}/resolve/{REVISION}/{name}",
        int(row["bytes"]),
        fetch,
        row["sha256"],
    )


def inventory(fetch: bool = False) -> dict:
    meta = snapshot_file(
        "meta.json", f"api/datasets/{DATASET}/revision/{REVISION}?blobs=true", 65536, fetch
    )
    manifest = snapshot_file(
        "manifest.csv", f"datasets/{DATASET}/raw/{REVISION}/manifest.csv", 1047, fetch, MANIFEST
    )
    records = []
    for row in manifest_rows(manifest, json.loads(meta)):
        task = Path(row["file"]).stem
        with zipfile.ZipFile(io.BytesIO(task_bytes(row, fetch))) as archive:
            check_entries(archive, task)
            record = row | {"bytes": int(row["bytes"]), "members": len(archive.infolist())}
            record["contract"] = task_details(archive, task)
            records.append(record)
    require({Path(r["file"]).stem for r in records} >= set(PILOTS), "incomplete pilot set")
    return {
        "dataset": DATASET,
        "revision": REVISION,
        "manifest_sha256": MANIFEST,
        "archives": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download missing public files only")
    print(json.dumps(inventory(parser.parse_args().fetch), indent=2))
