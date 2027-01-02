"""Screen paired local schematic/PCB sources. No native files leave the temporary workspace."""

import json
import math
import re
import shutil
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

from ..assembly.verify import _netlist
from ..board import child, children, kicad, read_board
from ..real.dataset import error_counts
from ..trial import kicad_version
from .overlap import _read
from .screen import LIMIT

PROTOCOL = "copperloop-network-screen-1"
SCALES = {
    "R": 1.0,
    "r": 1.0,
    "k": 1e3,
    "K": 1e3,
    "M": 1e6,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "m": 1e-3,
}


def parse_value(kind, label):
    """Conservative R/C subset. A capacitor must state its SI scale."""
    label = label.strip().replace("µ", "u").replace("μ", "u")
    if kind == "R":
        label = re.sub(r"(?:Ω|[Oo]hm)$", "", label).strip()
        scale = "[rRkKM]"
    elif kind == "C":
        label = label.removesuffix("F").strip()
        scale = "[pnum]"
    else:
        return None
    if match := re.fullmatch(rf"(\d+)({scale})(\d+)", label):
        value = float(match[1] + "." + match[3]) * SCALES[match[2]]
    elif match := re.fullmatch(rf"(\d+(?:\.\d+)?|\.\d+)\s*({scale})?", label):
        if kind == "C" and not match[2]:
            return None
        value = float(match[1]) * SCALES.get(match[2], 1)
    else:
        return None
    return value if math.isfinite(value) and value > 0 else None


def _ground(name):
    return name.rsplit("/", 1)[-1].upper() in ("GND", "AGND", "DGND", "0V", "VSS")


def _rail(name):
    net = name.rsplit("/", 1)[-1].upper()
    return _ground(name) or net.startswith(("+", "-", "VCC", "VBUS", "VDD", "VIN", "VBAT", "VOUT"))


def motifs(passives):
    found = []
    for p in passives:
        if p["ref"][0] != "R":
            continue
        for node, source in (p["nets"], p["nets"][::-1]):
            if _rail(node) or _ground(source):
                continue
            if _rail(source):
                found.append(
                    dict(type="pull_candidate", signal=node, series=p["ref"], source=source)
                )
            for sink in passives:
                if node not in sink["nets"]:
                    continue
                other = next(n for n in sink["nets"] if n != node)
                if not _ground(other):
                    continue
                found.append(
                    dict(
                        type="divider" if sink["ref"].startswith("R") else "rc",
                        signal=node,
                        source=source,
                        series=p["ref"],
                        shunt=sink["ref"],
                        ground=other,
                    )
                )
    return found


def verified_aliases(physical, schematic):
    """Resolve a literal slash only with a bijective name and exact whole-net pin evidence."""

    def canonical(name):
        return name.replace("{slash}", "/")

    src = Counter(map(canonical, physical))
    dest = Counter(map(canonical, schematic))
    pins = Counter(pin for group in physical.values() for pin in group)
    terminals = Counter(pin for group in schematic.values() for pin in group)
    return {
        raw: canonical(raw)
        for raw, attached in sorted(physical.items())
        if raw != canonical(raw)
        and src[canonical(raw)] == dest[canonical(raw)] == 1
        and len(attached) >= 2
        and attached == schematic.get(canonical(raw))
        and all(pins[pin] == terminals[pin] == 1 for pin in attached)
    }


def pin_groups(footprints, pins):
    physical = defaultdict(set)
    schematic = defaultdict(set)
    for fp in footprints:
        ref = next((p[2] for p in children(fp, "property") if p[1] == "Reference"), "")
        for pad in children(fp, "pad"):
            if ref and pad[1] and children(pad, "net"):
                physical[child(pad, "net")[1]].add((ref, pad[1]))
    for pin, name in pins.items():
        schematic[name].add(pin)
    return physical, schematic


def _passives(board, xml, *, match_by_pins=False):
    parts, pins = _netlist(xml)
    accepted = []
    excluded = Counter()
    footprints = children(read_board(board), "footprint")
    aliases = {}
    details = {}
    if match_by_pins:
        physical, schematic = pin_groups(footprints, pins)
        aliases = verified_aliases(physical, schematic)
        details["aliases"] = [
            dict(pcb=raw, xml=label, terminals=len(physical[raw])) for raw, label in aliases.items()
        ]
    for fp in footprints:
        props = {p[1]: p[2] for p in children(fp, "property")}
        ref = props.get("Reference", "")
        if not re.fullmatch("[RC][0-9]+", ref):
            continue
        value = props.get("Value", "")
        pads = sorted(children(fp, "pad"), key=lambda p: p[1])
        if [p[1] for p in pads] != ["1", "2"] or any(len(children(p, "net")) != 1 for p in pads):
            excluded["pads"] += 1
            continue
        pair = [child(p, "net")[1] for p in pads]
        if not all(pair) or pair[0] == pair[1]:
            excluded["nets"] += 1
            continue
        if parts.get(ref, (None, None))[1] != value or [
            aliases.get(name, name) for name in pair
        ] != [pins.get((ref, i)) for i in ("1", "2")]:
            excluded["schematic_mismatch"] += 1
            continue
        si = parse_value(ref[0], value)
        if si is None:
            excluded["units"] += 1
            continue
        accepted.append(dict(ref=ref, value=value, si=si, nets=pair))
    return dict(
        **details,
        passives=sorted(accepted, key=lambda r: r["ref"]),
        excluded=dict(excluded),
        motifs=sorted(motifs(accepted), key=lambda r: tuple(r.values())),
    )


def _issues(rows):
    return dict(
        Counter(
            (v["severity"] + "/" + v["type"] + ("/excluded" if v.get("excluded") else ""))
            for v in rows
        )
    )


def native(board, *, match_by_pins=False):
    base = board.parent
    sch = board.with_suffix(".kicad_sch").name
    kicad("sch", "erc", "--format", "json", "--severity-all", "-o", "scan.erc.json", sch, cwd=base)
    kicad("sch", "export", "netlist", "--format", "kicadxml", "-o", "scan.xml", sch, cwd=base)
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--schematic-parity",
        "--format",
        "json",
        "--severity-all",
        "-o",
        "scan.drc.json",
        board.name,
        cwd=base,
    )
    drc = json.loads((base / "scan.drc.json").read_bytes())
    erc = json.loads((base / "scan.erc.json").read_bytes())
    items = [v for s in erc["sheets"] for v in s["violations"]]
    errors, opens = error_counts(drc)
    details = dict(
        drc=_issues(drc["violations"]),
        erc=_issues(items),
        parity=_issues(drc["schematic_parity"]),
        errors=errors,
        opens=opens,
        **_passives(board, base / "scan.xml", match_by_pins=match_by_pins),
    )
    if (
        not erc["sheets"]
        or errors
        or opens
        or any(v["severity"] == "error" or v.get("excluded") for v in [*drc["violations"], *items])
    ):
        status = "design_issues"
    elif drc["schematic_parity"] or details["excluded"].get("schematic_mismatch"):
        status = "parity_issues"
    else:
        status = "candidate" if details["motifs"] else "no_motif"
    return dict(status=status, **details)


def copy_project(root, row, dest):
    project = root / row["family"]
    if project.is_symlink() or not project.is_dir():
        raise ValueError("source_directory")
    hashes = {}
    for p in sorted(project.rglob("*")):
        if p.is_symlink() or not p.resolve().is_relative_to(project.resolve()):
            raise ValueError("linked_source")
        if p.is_dir():
            continue
        if not p.is_file() or p.stat().st_size > LIMIT:
            raise ValueError("unsupported_source")
        hashes[p.relative_to(project).as_posix()] = sha256(p.read_bytes()).hexdigest()
    rel = Path(row["board"]).relative_to(row["family"])
    if rel.name.startswith("-"):
        raise ValueError("invalid_name")
    if rel.with_suffix(".kicad_sch").as_posix() not in hashes:
        raise ValueError("missing_schematic")
    for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        if hashes.get(rel.with_suffix(suffix).as_posix()) != row["hashes"].get(suffix):
            raise ValueError("digest_mismatch")
    shutil.copytree(project, dest, symlinks=True)
    for name, digest in hashes.items():
        p = dest / name
        if p.is_symlink() or sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError("copy_mismatch")
    return dest / rel, sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def survey(root, inventory, *, match_by_pins=False):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected local source directory")
    version = kicad_version()
    if version != "10.0.8":
        raise RuntimeError("Network screening requires KiCad 10.0.8")
    rows = []
    for row in _read(inventory):
        info = dict(board=row["board"], family=row["family"], prior=row["status"])
        rows.append(info)
        if row.get("errors") != 0 or row.get("opens") != 0:
            info["status"] = "prior_excluded"
            continue
        with TemporaryDirectory() as tmp:
            try:
                board, info["project_sha256"] = copy_project(root, row, Path(tmp) / "project")
                info.update(native(board, match_by_pins=match_by_pins))
            except RuntimeError as exc:
                info["status"] = "timeout" if "timed out" in str(exc) else "cli_error"
            except (KeyError, IndexError, ValueError, TypeError, ParseError, OSError) as exc:
                info["status"] = "unsupported"
                info["problem"] = (
                    str(exc)
                    if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc))
                    else type(exc).__name__
                )
        print(
            info["family"],
            info["status"],
            len(info.get("passives", [])),
            dict(Counter(m["type"] for m in info.get("motifs", []))),
            flush=True,
        )
    return dict(
        protocol="copperloop-network-screen-2" if match_by_pins else PROTOCOL,
        kicad=version,
        screen_sha256=sha256(inventory).hexdigest(),
        rows=rows,
        counts=dict(Counter(r["status"] for r in rows)),
    )


def run(args):
    if args.out.exists() or args.out.resolve().is_relative_to(args.source.resolve()):
        raise ValueError("Choose a fresh file outside the source directory")
    result = survey(args.source, args.inventory.read_bytes(), match_by_pins=args.match_by_pins)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(result["counts"]))
    return int(any(result["counts"].get(k) for k in ("cli_error", "timeout", "unsupported")))
