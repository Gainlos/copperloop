"""Local, policy-free preflight of KiCad project families."""

import json
import re
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely.errors import GEOSException

from ..board import child, children, read_board, refill
from ..evaluation.admission import grounds, signals
from ..real.dataset import error_counts
from ..trial import kicad_version

PROTOCOL = "copperloop-corpus-screen-1"
LIMIT = 32 * 1024 * 1024


def files(board):
    """The project rules are inputs. Never follow a linked board or sidecar."""
    return [board, board.with_suffix(".kicad_pro"), board.with_suffix(".kicad_dru")]


def fingerprint(root):
    """Same placed footprint anchors and undirected traces, ignoring IDs and net names.

    Translation is removed. This only flags potential reuse, never establishes independence.
    """
    anchors = [child(fp, "at")[1:3] for fp in children(root, "footprint")]
    edges = [(child(s, "start")[1:3], child(s, "end")[1:3]) for s in children(root, "segment")]
    points = anchors + [p for pair in edges for p in pair]
    if not points:
        return None
    x, y = min(points)

    def local(pt):
        return round((pt[0] - x) * 1e6), round((pt[1] - y) * 1e6)

    shape = [sorted(map(local, anchors)), sorted(sorted(map(local, pair)) for pair in edges)]
    return sha256(json.dumps(shape, separators=(",", ":")).encode()).hexdigest()


def _measure(path, info):
    drc = refill(path)
    errors, opens = error_counts(drc)
    info.update(
        errors=errors,
        opens=opens,
        warnings=sum(
            v["severity"] == "warning" and not v.get("excluded") for v in drc["violations"]
        ),
        excluded=sum(bool(v.get("excluded")) for v in drc["violations"]),
    )
    root = read_board(path)
    layers = [layer[1] for layer in child(root, "layers")[1:] if str(layer[1]).endswith(".Cu")]
    info.update(
        layers=layers, geometry=fingerprint(root), footprints=len(children(root, "footprint"))
    )
    if errors or opens:
        return "drc_or_open"
    if layers != ["F.Cu", "B.Cu"]:
        return "layer_count"
    if not next(grounds(root), None):
        return "no_reference"
    info["signals"] = sum(1 for _ in signals(root))
    return "candidate" if info["signals"] else "no_signal"


def screen_one(folder, board):
    rel = board.relative_to(folder)
    info = dict(
        board=rel.as_posix(), family=rel.parts[0] if len(rel.parts) > 1 else rel.stem, hashes={}
    )
    reason = None
    with TemporaryDirectory() as tmp:
        for src in files(board):
            if src.is_symlink():
                reason = "symlink"
                break
            if not src.is_file():
                if src.suffix != ".kicad_dru":
                    reason = "missing_project"
                continue
            if src.stat().st_size > LIMIT:
                with src.open("rb") as stream:
                    info["hashes"][src.suffix] = file_digest(stream, "sha256").hexdigest()
                reason = "size_limit"
                continue
            data = src.read_bytes()
            info["hashes"][src.suffix] = sha256(data).hexdigest()
            if src == board and (match := re.search(rb"\(version\s+(\d{8})\)", data[:1024])):
                info["format"] = int(match[1])
            (Path(tmp) / ("trial" + src.suffix)).write_bytes(data)
        if reason is None:
            try:
                reason = _measure(Path(tmp) / "trial.kicad_pcb", info)
            except RuntimeError as exc:
                reason = "timeout" if "timed out" in str(exc) else "cli_error"
            except (
                KeyError,
                IndexError,
                TypeError,
                ValueError,
                RecursionError,
                GEOSException,
            ) as exc:
                reason = "unsupported"
                info["problem"] = type(exc).__name__
    return dict(**info, status=reason)


def groups(rows):
    """Union overlapping families, exact board bytes and normalized geometry transitively."""
    members = {}
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, row in enumerate(rows):
        for key in (
            ("family", row["family"]),
            ("board", row["hashes"].get(".kicad_pcb")),
            ("geometry", row.get("geometry")),
        ):
            if key[1] is not None:
                parent[root(i)] = root(members.setdefault(key, i))
    clusters = {}
    for i, row in enumerate(rows):
        clusters.setdefault(root(i), []).append(row["board"])
    return sorted(sorted(group) for group in clusters.values())


def screen(folder):
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("Expected a local source directory")
    paths = sorted(folder.rglob("*.kicad_pcb"))
    if not paths:
        raise ValueError("No KiCad boards found")
    version = kicad_version()
    if not re.fullmatch(r"10\.0\.8(?:[-+.]\S+)?", version):
        raise RuntimeError("Screen protocol 1 requires KiCad 10.0.8")
    rows = []
    for p in paths:
        row = screen_one(folder, p)
        rows.append(row)
        print(len(rows), "/", len(paths), row["status"], flush=True)
    clusters = groups(rows)
    return dict(
        protocol=PROTOCOL,
        kicad=version,
        split="development",
        rows=rows,
        counts=dict(sorted(Counter(r["status"] for r in rows).items())),
        groups=clusters,
    )


def run(args):
    if (
        args.out.exists()
        or args.out.is_symlink()
        or args.out.resolve().is_relative_to(args.source.resolve())
    ):
        raise ValueError("Choose a fresh output file outside the source tree")
    data = screen(args.source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(data["counts"]))
    return int(any(s in data["counts"] for s in ("cli_error", "timeout")))
