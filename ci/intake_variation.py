"""Operator-side paired save diagnostic. No output contains source objects."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.intake import cohort, fetch, variation


def run(image, cache, entry, source):
    if entry["split"] == "holdout":
        raise ValueError("blind exclusion")
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "input"
        root.mkdir()
        for record in source["files"]:
            raw = (cache / entry["id"] / record["path"]).read_bytes()
            fetch._verify(raw, record)
            path = root / record["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            path.chmod(0o444)
        for sub in [root, *root.rglob("*")]:
            if sub.is_dir():
                sub.chmod(0o755)
        args = [
            "docker",
            "run",
            "--rm",
            "--platform",
            "linux/amd64",
            "--network",
            "none",
            "--pull=never",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--user",
            "65532:65532",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777",
            "--cpus",
            "2",
            "--memory",
            "2g",
            "--pids-limit",
            "128",
            "-w",
            "/tmp",
            "-v",
            f"{root}:/project:ro",
            "-v",
            f"{Path(__file__).resolve().parents[1] / 'src'}:/code:ro",
            "-e",
            "PYTHONPATH=/code",
            "-e",
            "HOME=/tmp",
            "-e",
            "LC_ALL=C",
            "-e",
            "XDG_CONFIG_HOME=/tmp/config",
            "-e",
            "XDG_CACHE_HOME=/tmp/cache",
            "--entrypoint",
            "python",
            "-i",
            image,
            "-m",
            "copperloop.intake.variation",
        ]
        data = subprocess.run(
            args,
            input=canonical(dict(entry=entry, source=source)),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=600,
        )
        return parse(data.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--image", required=True)
    parser.add_argument("--cache", default=fetch.DEFAULT_CACHE, type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    records = cohort.verify(args.archive)["records"]
    image = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", args.image], text=True
    ).strip()
    results = []
    for row, (entry, source) in zip(records, cohort.metadata(args.archive), strict=True):
        if row["repeat"] or entry["split"] == "holdout":
            continue
        print("Checking instability", row["id"], flush=True)
        results.append(run(image, args.cache, entry, source))
    with args.out.open("xb") as f:
        f.write(
            canonical(
                dict(
                    image=image,
                    effect="none",
                    rows=results,
                    code=digest(Path(variation.__file__).read_bytes()),
                    runner=digest(Path(__file__).read_bytes()),
                )
            )
        )


if __name__ == "__main__":
    main()
