"""Lock the engineering screen before native extraction and report all projects."""

import re
import secrets
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, digest, parse
from ..suite.pack import require
from . import fetch, screen

ENGINE = "10.0.8"


def metadata(archive):
    manifest = archive / "sources.json"
    sources = fetch.read_lock(manifest, archive / "source-lock.json")["sources"]
    return list(zip(fetch.read_manifest(manifest), sources, strict=True))


def policy(archive):
    root = Path(__file__).parent
    return dict(
        protocol="copperloop-source-admission-1",
        kicad=ENGINE,
        sources={
            name: digest((root / name).read_bytes())
            for name in ("cohort.py", "screen.py", "fetch.py")
        },
        inputs={
            name: digest((archive / name).read_bytes())
            for name in ("PLAN.md", "sources.json", "source-lock.json")
        },
    )


def lock(archive):
    expected = canonical(policy(archive))
    require((archive / "protocol.json").read_bytes() == expected, "screen_changed")
    return digest(expected)


def sha(value):
    return bool(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value))


def validate(entry, result):
    require(result["id"] == entry["id"], "screen_identity")
    base = {"id", "issue"}
    more = {"violations", "saved_sha256"}
    issue = result["issue"]
    if issue is not None:
        require(issue in (*screen.STAGES, "container", "timeout"), "screen_error")
    if issue is not None and issue != "connectivity":
        require(set(result) == base, "unexpected_fields")
        return
    require(set(result) == (base | more if issue else base | more | {"structure"}), "screen_fields")
    require(
        sha(result["saved_sha256"]) and set(result["violations"]) == set(screen.GROUPS),
        "screen_evidence",
    )
    for v in result["violations"].values():
        require(
            set(v) == set(screen.LEVELS) and all(type(k) is int and k >= 0 for k in v.values()),
            "diagnostics",
        )
    if issue:
        return
    state = result["structure"]
    counts = {"parts", "linked", "nets", "unmatched", "changed", "differences"}
    require(
        set(state) == counts | {"circuit_sha256", "layout_sha256"}
        and all(type(state[k]) is int and state[k] >= 0 for k in counts)
        and state["parts"] == state["linked"] + state["unmatched"]
        and state["changed"] <= state["linked"]
        and sha(state["circuit_sha256"])
        and sha(state["layout_sha256"]),
        "screen_structure",
    )
    require(
        (state["circuit_sha256"] == state["layout_sha256"])
        == (state["changed"] == state["unmatched"] == state["differences"] == 0),
        "match_invariant",
    )


def _one(image, folder, entry, source):
    src = Path(__file__).resolve().parents[2]
    name = "intake-" + secrets.token_hex(16)
    args = [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--pull=never",
        "--platform",
        "linux/amd64",
        "--network",
        "none",
        "--user",
        "65532:65532",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--read-only",
        "--memory",
        "2g",
        "--pids-limit",
        "128",
        "--cpus",
        "2",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777",
        "-w",
        "/tmp",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-e",
        "HOME=/tmp",
        "-e",
        "XDG_CACHE_HOME=/tmp/cache",
        "-e",
        "XDG_CONFIG_HOME=/tmp/config",
        "-e",
        "LC_ALL=C",
        "-e",
        "PYTHONPATH=/code",
        "-v",
        f"{src}:/code:ro",
        "-v",
        f"{folder.resolve()}:/project:ro",
        "--entrypoint",
        "python",
        "-i",
        image,
        "-m",
        "copperloop.intake.screen",
    ]
    try:
        completed = subprocess.run(
            args,
            input=canonical(dict(entry=entry, source=source)),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20, check=False)
        return dict(id=entry["id"], issue="timeout")
    if completed.returncode:
        return dict(id=entry["id"], issue="container")
    return parse(completed.stdout)


def staged(image, cache, entry, source):
    # Only a read-only data copy of this one project enters the engine sandbox.
    with TemporaryDirectory() as temp:
        folder = Path(temp) / "input"
        folder.mkdir()
        for record in source["files"]:
            p = folder / record["path"]
            p.parent.mkdir(parents=True, exist_ok=True)
            blob = (cache / entry["id"] / record["path"]).read_bytes()
            fetch._verify(blob, record)
            p.write_bytes(blob)
            p.chmod(0o444)
        for subdir in [folder, *folder.rglob("*")]:
            if subdir.is_dir():
                subdir.chmod(0o755)
        return _one(image, folder, entry, source)


def run(archive, cache, image, out):
    identity = lock(archive)
    fetch.fetch_sources(archive / "sources.json", cache, archive / "source-lock.json")
    image_id = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image], text=True
    ).strip()
    require(image_id.startswith("sha256:") and sha(image_id[7:]), "image")
    rows = []
    out.mkdir(exist_ok=False, parents=True)
    for entry, source in metadata(archive):
        result = staged(image_id, cache, entry, source)
        validate(entry, result)
        rows.append(result)
        (out / (entry["id"] + ".json")).write_bytes(canonical(result))
        print(entry["id"], result["issue"] or "measured", flush=True)
    require(identity == lock(archive), "protocol_drift")
    (out / "measurements.json").write_bytes(
        canonical(dict(policy=identity, image=image_id, rows=rows))
    )


def aggregate(archive, first, second):
    policy_id = lock(archive)
    require(
        all(
            data["policy"] == policy_id and set(data) == {"policy", "image", "rows"}
            for data in (first, second)
        )
        and first["image"] == second["image"]
        and re.fullmatch("sha256:[0-9a-f]{64}", first["image"]),
        "execution_identity",
    )
    references = metadata(archive)
    identities = []
    results = []
    for (row, source), a, b in zip(references, first["rows"], second["rows"], strict=True):
        validate(row, a)
        validate(row, b)
        files = {f["path"]: f["sha256"] for f in source["files"]}
        identities.append(
            {
                row["repo"].casefold(),
                files[row["pcb"]],
                files[row["schematic"]],
                *(r["structure"]["circuit_sha256"] for r in (a, b) if "structure" in r),
            }
        )
    for ((row, _), a, b), ids in zip(
        zip(references, first["rows"], second["rows"], strict=True), identities, strict=True
    ):
        duplicate = any(ids is not i and ids & i for i in identities)
        repeat = a == b
        blockers = screen.blockers(a)
        if duplicate:
            blockers.append("duplicate")
        if not repeat:
            blockers.append("replay")
        status = (
            "unresolved" if a["issue"] or not repeat else "blocked" if blockers else "structural"
        )
        results.append(
            {k: row[k] for k in ("id", "family", "split")}
            | dict(status=status, blockers=blockers, repeat=repeat, observations=a)
        )
    counts = {
        name: dict(Counter(r["status"] for r in results if r["split"] == name))
        for name in ("dev", "holdout", "reserve")
    }
    return dict(counts=counts, records=results, admitted_tasks=0)


def verify(archive):
    blobs = [(archive / f"measurements-{i}.json").read_bytes() for i in (1, 2)]
    report = aggregate(archive, *map(parse, blobs))
    require(canonical(report) == (archive / "summary.json").read_bytes(), "summary_changed")
    require(
        canonical([digest(b) for b in blobs]) == (archive / "results.lock").read_bytes(),
        "measurement_changed",
    )
    return report
