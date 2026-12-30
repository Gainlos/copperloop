"""Read-only pinned sources, public orders and fresh tasks. No oracle is sent to policies."""

import hashlib
import json
from pathlib import Path
from urllib.parse import quote

from ..board import read_board, refill
from ..real.dataset import error_counts
from ..real.sources import check, get_bytes
from .board import bind, thermostat, write_route


def registry():
    return json.loads(Path(__file__).with_name("tasks.json").read_bytes())


def source_files(project, source, cache, *, fetch=False):
    result = {}
    for path, digest in source["files"].items():
        f = cache / project / source["commit"] / Path(path).name
        if not f.exists() and fetch:
            repo, rev = source["repo"], source["commit"]
            try:
                content = get_bytes(f"https://raw.githubusercontent.com/{repo}/{rev}/{quote(path)}")
            except OSError:
                content = get_bytes(
                    f"https://api.github.com/repos/{repo}/contents/{quote(path)}?ref={rev}"
                )
            check(content, digest, path)
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(content)
        content = f.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("Unexpected project input")
        result[f.suffix if f.suffix.startswith(".kicad_") else "license"] = content
    return result


def normalized(source, folder):
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "base.kicad_pcb"
    for suffix in (".kicad_pcb", ".kicad_pro"):
        path.with_suffix(suffix).write_bytes(source[suffix])
    (folder / "UPSTREAM-LICENSE").write_bytes(source["license"])
    if error_counts(refill(path)) != (0, 0):
        raise ValueError("Source DRC errors or opens")
    return path, read_board(path)


def prepare(task, folder, cache):
    if task == "E14":
        return thermostat(folder, cache)
    record = registry()[task]
    spec = record["spec"]
    files = source_files(spec["project"], record["source"], cache)
    before, root = normalized(files, folder)
    start = folder / "start.kicad_pcb"
    write_route(with_opening(root, spec, record.get("opening")), spec, record["start"], start)
    start.with_suffix(".kicad_pro").write_bytes(before.with_suffix(".kicad_pro").read_bytes())
    if error_counts(refill(start)) != (0, 0):
        raise ValueError("Changed initial DRC")
    return bind(spec, start)


def with_opening(root, spec, opening):
    """Optional controlled disturbance on an otherwise genuine two-layer project."""
    if not opening:
        return root
    from copy import deepcopy

    from sexpdata import loads
    from shapely import box

    from ..board import children
    from ..planning.geometry import net
    from ..real.edit import fill
    from ..return_path.fixtures import polygon

    edited = deepcopy(root)
    for z in children(edited, "zone"):
        if net(z) == spec["ground"] and fill(z, "B.Cu").contains(box(*opening)):
            z.append(loads(polygon(opening)))
            return edited
    raise ValueError("Missing backing pour")
