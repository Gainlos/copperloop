"""Explicit downloads only. Never run upstream code or follow mutable branches."""

import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from urllib.request import Request, urlopen

SOURCES = json.loads(Path(__file__).with_name("sources.json").read_bytes())
PLACEMENT_SOURCES = json.loads(Path(__file__).with_name("placement.json").read_bytes())
DEFAULT_CACHE = Path("runs") / "upstream"
MAX_BYTES = 2_000_000


def get_bytes(url: str) -> bytes:
    headers = {"Accept": "application/vnd.github.raw+json", "User-Agent": "CopperLoop"}
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return response.read(MAX_BYTES + 1)


def read_source(project: str, cache: Path, *, fetch: bool = False) -> dict[str, bytes]:
    entry = SOURCES[project] if project in SOURCES else PLACEMENT_SOURCES[project]
    folder = cache / project / entry["commit"]
    files = {}
    for path, digest in entry["files"].items():
        dest = folder / Path(path).name
        if not dest.is_file():
            if not fetch:
                raise ValueError(f"Missing {project} files. Run copperloop bench fetch first.")
            url = (
                f"https://raw.githubusercontent.com/{entry['repo']}/{entry['commit']}/{quote(path)}"
            )
            try:
                data = get_bytes(url)
            except OSError:
                api = f"https://api.github.com/repos/{entry['repo']}/contents/{quote(path)}?ref={entry['commit']}"
                data = get_bytes(api)
            check(data, digest, path)
            folder.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(data)
            Path(tmp.name).replace(dest)
        data = dest.read_bytes()
        check(data, digest, path)
        files[dest.suffix or "license"] = data
    return files


def check(data: bytes, digest: str, name: str):
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {name}. Use a clean --cache directory.")


def download(cache: Path) -> int:
    for name, entry in (SOURCES | PLACEMENT_SOURCES).items():
        read_source(name, cache, fetch=True)
        print(f"Verified {entry['repo']} @ {entry['commit'][:12]}", flush=True)
    return 0


def copy_rules(before: Path, candidate: Path):
    source = before.with_suffix(".kicad_pro")
    if source.is_file():
        candidate.with_suffix(".kicad_pro").write_bytes(source.read_bytes())
