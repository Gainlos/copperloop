"""Append-only dialogue commits. Re-run every action and verify the externally retained head."""

import secrets
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..revision import core
from . import tools
from .tools import need

MAX_BYTES = 80000
PROTOCOL = "sns07-session-v1"


def code():
    return {
        k: digest(Path(__file__).with_name(k + ".py").read_bytes())
        for k in ("ledger", "tools", "probe", "survey", "mcp")
    }


def request(raw):
    need(0 < len(raw) <= MAX_BYTES, "input_size")
    try:
        data = parse(raw)
        need(len(canonical(data)) <= MAX_BYTES, "input_size")
        return data
    except (TypeError, UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError("input_shape") from exc


def load(path, limit=MAX_BYTES):
    need(
        not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1, "linked_or_missing"
    )
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    need(len(raw) <= limit, "input_size")
    return raw


def initialize(root, pcb, brief, initial=None, protected=()):
    core._fresh(root, protected)
    dialog = tools.Dialogue(pcb, brief, initial)
    inputs = {"source.pcb": pcb, "brief.md": brief}
    if initial is not None:
        inputs["draft.json"] = canonical(initial)
    meta = dict(
        protocol=PROTOCOL, nonce=secrets.token_hex(16), inputs=core._index(inputs), modules=code()
    )
    root.mkdir(parents=True)
    core._write_snapshot(root / "input", inputs)
    (root / "calls").mkdir()
    core._write_record(root / "start.json", meta)
    return dict(head=digest(canonical(meta)), **dialog.status())


def open_session(root, expected=None):
    need(not root.is_symlink() and root.is_dir(), "missing_session")
    need({p.name for p in root.iterdir()} == {"start.json", "input", "calls"}, "session_layout")
    meta = request(load(root / "start.json"))
    need(
        type(meta) is dict
        and set(meta) == {"protocol", "nonce", "inputs", "modules"}
        and meta["protocol"] == PROTOCOL
        and meta["modules"] == code(),
        "session_identity",
    )
    need(type(meta["nonce"]) is str and len(meta["nonce"]) == 32, "invalid_nonce")
    inputs = meta["inputs"]
    need(
        type(inputs) is dict
        and {"source.pcb", "brief.md"} <= inputs.keys() <= {"source.pcb", "brief.md", "draft.json"},
        "input_manifest",
    )
    base = root / "input"
    need(
        not base.is_symlink()
        and base.is_dir()
        and inputs.keys() == {p.name for p in base.iterdir()},
        "input_layout",
    )
    files = {
        name: load(base / name, 512 * 1024 if name == "source.pcb" else MAX_BYTES)
        for name in inputs
    }
    need(core._index(files) == inputs, "input_drift")
    initial = request(files["draft.json"]) if "draft.json" in files else None
    dialog = tools.Dialogue(files["source.pcb"], files["brief.md"], initial)
    calls = root / "calls"
    need(not calls.is_symlink() and calls.is_dir(), "calls_layout")
    head = digest(canonical(meta))
    events = []
    for index, path in enumerate(sorted(calls.iterdir()), 1):
        need(
            index <= tools.MAX and path.name == filename(index) and dialog.state == "editing",
            "event_sequence",
        )
        raw = load(path, MAX_BYTES * 2)
        event = parse(raw)
        need(
            type(event) is dict
            and set(event) == {"previous", "call", "response"}
            and head == event["previous"],
            "chain_drift",
        )
        call = event["call"]
        need(
            type(call) is dict
            and set(call) == {"tool", "args"}
            and len(canonical(call)) <= MAX_BYTES,
            "call_shape",
        )
        response = dialog.call(**call)
        need(
            event["response"] == digest(canonical(response)) and raw == canonical(event),
            "response_drift",
        )
        events.append(
            dict(
                tool=call["tool"],
                ok=response["ok"],
                revision=response["revision"],
                outcome=response.get("error") or response["result"].get("status"),
            )
        )
        head = digest(raw)
    need(expected is None or head == expected, "stale_session")
    return dialog, initial, head, events


def filename(index):
    return f"{index:02d}.json"


def step(root, head, call):
    need(type(head) is str and type(call) is dict and set(call) == {"tool", "args"}, "call_shape")
    action = request(canonical(call))
    dialog, _, previous, events = open_session(root, head)
    response = dialog.call(**action)
    if response.get("error") in ("budget_exhausted", "already_submitted"):
        return head, response
    event = dict(previous=previous, call=action, response=digest(canonical(response)))
    try:
        core._write_record(root / "calls" / filename(len(events) + 1), event)
    except FileExistsError as exc:
        raise ValueError("session_busy") from exc
    return digest(canonical(event)), response
