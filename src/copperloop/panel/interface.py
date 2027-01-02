"""A declaration can request routing or specify all wire primitives and decoding cells."""

from pathlib import Path

from ..blind.workorder import canonical, parse
from ..chord import assembly, build, decoder, matrix, study
from ..chord import audit as electrical
from ..engineering.review import fingerprint
from ..ensemble import orders
from ..transferlab.contract import need
from . import intake

MAX_FILE = 262144
PROBES = 12
ROUTES = 6


def brief(groups):
    actions = orders.actions(groups)
    return dict(
        groups=[list(p) for p in groups],
        actions=len(actions),
        keys=9,
        max_diodes=2,
        slots="slots[k] = 3*row + column. Use every slot 0..8 exactly once.",
        diodes="One integer per key. Bare 0, column anode +1, reversed -1.",
        required="Recover idle, singles, all pairs and triples containing any required group. No history.",
        scan="Drive each row low in order. Sample C0..C2, 0 if low. Pack R0 C0 first (MSB).",
        table="Optional 512 words indexed by scan. Return bit k for key k, 65535 for unsupported. Omit to synthesize.",
        preview="Ideal digital only. No voltage, saved copper, or task success guarantee.",
        cost="Prefer fewer diodes then minimize wire grid units plus 18 per via.",
        max_probes=PROBES,
        max_routes=ROUTES,
        submissions=1,
    )


def directory(root: Path):
    """Only open ordinary files. Empty folders and extra entries are rejected too."""
    need(root.is_dir() and not root.is_symlink(), "project_folder")
    data = {}
    for base in (root, root / "Chord.pretty"):
        need(base.is_dir() and not base.is_symlink(), "library_folder")
        for p in base.iterdir():
            need(not p.is_symlink(), "linked_entry")
            if p == root / "Chord.pretty":
                continue
            need(len(data) < 11 and p.is_file() and p.stat().st_nlink == 1, "project_file")
            with p.open("rb") as stream:
                value = stream.read(MAX_FILE + 1)
            need(len(value) <= MAX_FILE, "entry_size")
            data[p.relative_to(root).as_posix()] = value
    intake.read(data)
    return data


def request(raw):
    need(type(raw) is bytes and len(raw) <= MAX_FILE, "proposal_size")
    try:
        obj = parse(raw)
        need(
            type(obj) is dict
            and set(obj) <= {"slots", "diodes", "table", "wires"}
            and {"slots", "diodes"} <= set(obj),
            "proposal_keys",
        )
        matrix._check_board(obj["slots"], obj["diodes"])
        if "table" in obj:
            decoder.emit(obj["table"])
        if "wires" in obj:
            assembly.validate(obj["wires"], assembly.plan(obj["slots"], obj["diodes"])[-1])
        return obj
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("invalid_proposal") from exc


def make(groups, obj):
    clean = request(canonical(obj))
    actions = orders.actions(groups)
    files = build.project(actions=actions, **clean)
    actual = intake.read(files)
    for k, expected in clean.items():
        need(canonical(actual[k]) == canonical(expected), "handoff")
    return files


def preview(groups, slots, diodes):
    """Public collision feedback is computed without evaluator data or stored solutions."""
    matrix._check_board(slots, diodes)
    first = {}
    for action in orders.actions(groups):
        bits = matrix.signature(slots, diodes, action)
        if bits in first:
            return dict(ok=False, first=list(first[bits]), second=list(action), bits=bits)
        first[bits] = action
    return dict(ok=True)


def cost(parts):
    x = parts["wires"]
    length = sum(abs(a - c) + abs(b - d) for _, _, a, b, c, d in x["tracks"])
    return dict(
        diodes=sum(map(abs, parts["diodes"])),
        vias=len(x["vias"]),
        length=length,
        quality=length + 18 * len(x["vias"]),
    )


def describe(groups, files):
    parsed = intake.read(files)
    result = preview(groups, parsed["slots"], parsed["diodes"])
    table = decoder.synthesize(parsed["slots"], parsed["diodes"], orders.actions(groups))
    return dict(
        sha256=fingerprint(files),
        logical=result,
        cost=cost(parsed),
        table_matches=table == parsed["table"],
        native=False,
    )


def board(files):
    return {k: v for k, v in files.items() if k != decoder.FILE}


def score(groups, files, record):
    """Offline review of the exact delivered bytes under an independently measured board."""
    parsed = intake.read(files)
    actions = orders.actions(groups)
    substrate = board(files)
    brief = dict(
        submission=fingerprint(files), board=fingerprint(substrate), conditions=study.pin(groups)
    )
    if record["status"] == "unresolved":
        return dict(brief, status="unresolved", issue=record.get("issue", "native"))
    if record["status"] == "physical_failure":
        return dict(brief, status="physical_failure", issue=record["physical"]["issue"])
    actual = electrical.panel(brief["board"], substrate, record)
    slots, diodes = actual["slots"], actual["diodes"]
    need(slots == parsed["slots"] and diodes == parsed["diodes"], "independent_readback")
    seen = {}
    collision = None
    for a in actions:
        bits = matrix.signature(slots, diodes, a)
        if bits in seen and collision is None:
            collision = dict(first=list(seen[bits]), second=list(a), bits=bits)
        seen[bits] = a
    measured = electrical.score(record, actions, parsed["table"])
    status = measured["status"]
    if status == "pass" and collision:
        status = "ideal_collision"
    return dict(
        brief, status=status, logical_collision=collision, signal=measured, cost=actual["cost"]
    )


def execute(groups, files, image):
    intake.read(files)
    record = study.execute(board(files), image)
    return dict(result=score(groups, files, record), record=record)
