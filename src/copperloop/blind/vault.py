"""Custodian operations. No authored program is imported or copied to the release."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from ..design.contract import BLANK, decode
from ..functional.grade import write_json
from . import kit
from .ac import predict
from .grade import grade
from .workorder import DEV, PROTOCOL, canonical, check, digest, parse

IDS = ("H01", "H02")
CONTROL = {
    "blank": "physical_failure",
    "first": "pass",
    "second": "pass",
    "fault": "electrical_failure",
}


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32768:
        raise ValueError("private_input")
    return path.read_bytes()


def _shape(design):
    # Reference-, polarity- and value-independent. B is the only free net.
    return sorted((ref[0], *sorted(pair)) for ref, pair in design["netlist"].items())


def _layout(design):
    return canonical(sorted((ref[0], *point) for ref, point in design["place"].items()))


def _cases(task):
    return tuple(
        sorted(
            canonical({k: float(c[k]) for k in ("hz", "vin", "aux", "load")}) for c in task["cases"]
        )
    )


def distinct(rows):
    tasks = [DEV, *(t for t, _ in rows)]
    for key in ("source", "family", "id", "title", "brief"):
        if len({t[key].strip().casefold() for t in tasks}) != len(tasks):
            raise ValueError("shared_" + key)
    if len({_cases(t) for t in tasks}) != len(tasks):
        raise ValueError("shared_stimuli")
    seen = set()
    for _, designs in rows:
        first, second = designs
        if _shape(first) == _shape(second):
            raise ValueError("same_graph")
        here = {_layout(d) for d in designs}
        if seen.intersection(here):
            raise ValueError("shared_placement")
        seen.update(here)


def _fault(task, design):
    from ..functional.spec import si

    # A single, procurable substitution must break behavior while CAD stays clean.
    for ref in sorted(design["bom"]):
        for label in kit.VALUES[ref[0]]:
            if design["bom"][ref] == label:
                continue
            changed = deepcopy(design)
            changed["bom"][ref] = label
            if kit.inventory.purchase(changed["bom"])["shortage"]:
                continue
            values = {r: si(v) for r, v in changed["bom"].items()}
            for c in task["cases"]:
                y = predict(task["family"], c, changed["netlist"], values)
                if any(y[k] < lo - 1e-4 or y[k] > hi + 1e-4 for k, (lo, hi) in c["checks"].items()):
                    return changed
    raise ValueError("no_sensitive_part")


def _receipt(result):
    return {
        "status": result["status"],
        "engines": result["engines"],
        "submitted": result["submitted"],
        "saved": result["artifacts"]["submission.kicad_pcb"],
        "gates": result["gates"],
        "measurements": digest(canonical(result["electrical"])),
    }


def qualify(task, designs, folder):
    subjects = {
        "blank": BLANK,
        "first": designs[0],
        "second": designs[1],
        "fault": _fault(task, designs[0]),
    }
    summary = {}
    for name, d in subjects.items():
        source = folder / name / "delivery"
        kit.write(source, kit.artifacts(task["id"], canonical(d)))
        result = grade(task, source, folder / name / "private")
        if result["status"] != CONTROL[name]:
            raise ValueError(f"qualification/{task['id']}/{name}/{result['status']}")
        summary[name] = _receipt(result)
    return summary


def _protocol_id():
    root = Path(__file__).resolve().parents[1]
    paths = [
        *root.glob("blind/*.py"),
        *(
            root / p
            for p in (
                "assembly/schematic.py",
                "assembly/verify.py",
                "design/contract.py",
                "design/physical.py",
                "design/trace.py",
                "design/render.py",
                "functional/fixture.py",
                "functional/grade.py",
                "functional/spec.py",
                "functional/spice.py",
                "blind/instruction.md",
                "design/grade.py",
                "models.py",
                "board.py",
                "trial.py",
            )
        ),
    ]
    return digest(
        canonical({p.relative_to(root).as_posix(): digest(p.read_bytes()) for p in paths})
    )


def _fingerprint(folder):
    paths = sorted(folder.rglob("*"))
    if any(p.is_symlink() for p in paths):
        raise ValueError("linked_private_file")
    return digest(
        canonical(
            {p.relative_to(folder).as_posix(): digest(p.read_bytes()) for p in paths if p.is_file()}
        )
    )


def freeze(author, out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows = []
    for key in IDS:
        folder = author / key
        if folder.is_symlink() or {p.name for p in folder.iterdir()} != {
            "public.json",
            "first.json",
            "second.json",
        }:
            raise ValueError("author_files")
        task = check(parse(_read(folder / "public.json")))
        if task["id"] != key:
            raise ValueError("brief_identity")
        designs = [
            decode(_read(folder / f"{n}.json"), stock=kit.VALUES) for n in ("first", "second")
        ]
        rows.append((task, designs))
    distinct(rows)
    products = {}
    for task, designs in rows:
        key = task["id"]
        folder = out / key
        kit.write(folder / "public", kit.bundle(task))
        summary = qualify(task, designs, folder / "qualification")
        write_json(folder / "controls.json", summary)
        products[key] = dict(
            kit=kit.bundle_id(task), evidence=_fingerprint(folder), controls=CONTROL
        )
    # Publish only a commitment. No partial success ever writes this marker.
    lock = dict(protocol=PROTOCOL, implementation=_protocol_id(), products=products)
    (out / "lock.json").write_bytes(canonical(lock))
    return lock


def verify(vault, lock):
    raw = _read(lock)
    if (
        vault.is_symlink()
        or lock.resolve().is_relative_to(vault.resolve())
        or lock.samefile(vault / "lock.json")
        or raw != _read(vault / "lock.json")
    ):
        raise ValueError("external_lock")
    expected = parse(raw)
    if (
        expected["implementation"] != _protocol_id()
        or expected["protocol"] != PROTOCOL
        or set(expected["products"]) != set(IDS)
    ):
        raise ValueError("protocol_drift")
    states = {}
    for key, item in expected["products"].items():
        folder = vault / key
        if folder.is_symlink() or _fingerprint(folder) != item["evidence"]:
            raise ValueError("private_drift")
        task = read_task(folder / "public")
        if task["id"] != key or kit.bundle_id(task) != item["kit"] or item["controls"] != CONTROL:
            raise ValueError("kit_drift")
        states[key] = "sealed"
        for suffix, value in [("issued", item["kit"].encode()), ("retired", b"development\n")]:
            marker = vault / f"{key}.{suffix}"
            if marker.exists() or marker.is_symlink():
                if _read(marker) != value:
                    raise ValueError("exposure_marker")
                states[key] = suffix
    return states


def read_task(folder):
    data = parse(_read(folder / "requirements.json"))
    if not isinstance(data, dict) or not data.keys() >= DEV.keys():
        raise ValueError("wrong_requirements")
    task = check({k: data[k] for k in DEV})
    if any(
        _read(folder / name) != expected
        for name, expected in kit.bundle(task).items()
        if name != "design.json"
    ):
        raise ValueError("wrong_requirements")
    return task


def issue(vault, lock, key, out):
    if verify(vault, lock).get(key) != "sealed":
        raise ValueError("already_exposed")
    if out.exists() or out.resolve().is_relative_to(vault.resolve()):
        raise ValueError("public_destination")
    task = read_task(vault / key / "public")
    # Reserve before copying, even if export is interrupted.
    with (vault / (key + ".issued")).open("x") as f:
        f.write(kit.bundle_id(task))
    kit.write(out, kit.bundle(task))


def retire(vault, lock, key):
    if key not in verify(vault, lock):
        raise ValueError("product_id")
    with (vault / (key + ".retired")).open("x") as f:
        f.write("development\n")


def issued_task(vault, lock, key):
    if verify(vault, lock).get(key) != "issued":
        raise ValueError("requires_issued_product")
    return read_task(vault / key / "public")


def replay(vault, lock):
    """Regrade the original deliveries in disposable directories, without issuing a kit."""
    states = verify(vault, lock)
    for key in states:
        folder = vault / key
        task = read_task(folder / "public")
        receipts = parse(_read(folder / "controls.json"))
        for name, status in CONTROL.items():
            with TemporaryDirectory() as tmp:
                result = grade(
                    task, folder / "qualification" / name / "delivery", Path(tmp) / "evidence"
                )
                if result["status"] != status or _receipt(result) != receipts[name]:
                    raise ValueError("replay_mismatch")
    return {"products": len(states), "verified": len(states) * len(CONTROL), "states": states}
