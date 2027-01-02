"""Strict byte-delta check for two controlled v47 exports, with no file access.

The host independently authenticates the source and both full exports. This
check establishes only the permitted change from a trusted first export.
No KiCad resave, comments, whitespace, reordering or other edits are allowed.
"""

import re
from hashlib import sha256
from pathlib import PurePosixPath

from sexpdata import ExpectClosingBracket, ExpectNothing, ExpectSExp, Symbol, loads

from copperloop.blind.workorder import canonical, parse
from copperloop.transferlab.contract import JOBS, uid, validate

_BILL = "monitor-bom.csv"
_PLAN = "channels.json"
_FIELDS = ("series_k", "shunt_k")


class _Denied(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise _Denied(reason)


def _paths(before, after):
    for snapshot in (before, after):
        _need(
            type(snapshot) is dict
            and all(
                type(key) is str
                and key
                and key.isprintable()
                and not key.startswith("/")
                and "\\" not in key
                and all(p not in ("", ".", "..") for p in key.split("/"))
                and type(raw) is bytes
                for key, raw in snapshot.items()
            ),
            "snapshot",
        )
    _need(before.keys() == after.keys() and {_BILL, _PLAN} <= before.keys(), "file_set")
    # Intake requires a common project/board/sheet stem. Additional unrelated
    # files stay frozen, including any project-specific licensing material.
    stems = []
    for name in before:
        if not name.endswith(".kicad_pcb"):
            continue
        p = PurePosixPath(name)
        sch = str(p.with_suffix(".kicad_sch"))
        required = {
            str(p.with_suffix(".kicad_pro")),
            sch,
            *(
                str(p.parent / k)
                for k in (
                    "CopperLoop.kicad_sym",
                    "CopperLoop.pretty/R0603.kicad_mod",
                    "CopperLoop.pretty/TP15.kicad_mod",
                    "fp-lib-table",
                    "sym-lib-table",
                )
            ),
        }
        if required <= before.keys() and b'"CopperLoop:R0603"' in before[name]:
            stems.append((sch, name))
    _need(len(stems) == 1, "project_scope")
    return stems[0]


def _channels(job, raw):
    _need(0 < len(raw) <= 16384, "plan_size")
    plan = parse(raw)
    _need(
        type(plan) is dict
        and plan.keys() == {"job", "channels"}
        and plan["job"] == job
        and canonical(plan) == raw,
        "plan",
    )
    validate(job, plan["channels"])
    return plan["channels"]


def _parts(job, channels):
    """Map physical roles independently of the compiler's part emitter."""
    parts = {}
    for i, source in enumerate(JOBS[job]):
        out = f"/PROBE{i}"
        for j, net in enumerate((source, "GND")):
            value = channels[i][_FIELDS[j]]
            parts[f"R{701 + 2 * i + j}"] = (f"{value}k", "CopperLoop:R0603", [net, out])
        parts[f"TP{701 + i}"] = (f"MON{i + 1}", "CopperLoop:TP15", [out])
    return parts


def _bill(parts):
    content = ["reference,value,footprint,quantity,populate"]
    for ref, (value, lib, _) in parts.items():
        populate = "no" if ref.startswith("TP") else "yes"
        content.append(f"{ref},{value},{lib},1,{populate}")
    return ("\n".join(content) + "\n").encode()


def _rows(obj, name):
    key = Symbol(name)
    return [r for r in obj[1:] if type(r) is list and r and r[0] == key]


def _one(obj, name):
    rows = _rows(obj, name)
    _need(len(rows) == 1 and len(rows[0]) == 2, "binding")
    return rows[0][1]


def _bindings(raw, parts, *, pcb):
    """Require genuine top-level device instances even if text repeats in comments."""
    root = loads(raw.decode("utf-8"))
    kind = "footprint" if pcb else "symbol"
    _need(
        type(root) is list and root and root[0] == Symbol("kicad_pcb" if pcb else "kicad_sch"),
        "document",
    )
    found = set()
    for item in _rows(root, kind):
        props = _rows(item, "property")
        refs = [p[2] for p in props if p[1] == "Reference"]
        known = [ref for ref in refs if ref in parts]
        if not known:
            continue
        _need(len(refs) == 1 and refs[0] not in found, "duplicate_reference")
        ref = refs[0]
        found.add(ref)
        value, lib, nets = parts[ref]
        _need(_one(item, "uuid") == uid(kind, ref), "binding")
        _need(
            [p[2] for p in props if p[1] == "Value"] == [value],
            "pcb_value" if pcb else "schematic_value",
        )
        if pcb:
            _need(
                item[1] == lib
                and _one(item, "path") == "/" + uid("symbol", ref)
                and _one(item, "layer") == "B.Cu",
                "footprint",
            )
            pads = [(p[1], _one(p, "net")) for p in _rows(item, "pad")]
            _need(pads == [(str(i), n) for i, n in enumerate(nets, 1)], "pads")
        else:
            _need(
                _one(item, "lib_id") == lib
                and [p[2] for p in props if p[1] == "Footprint"] == [lib],
                "symbol",
            )
            _need(
                [p[1] for p in _rows(item, "pin")] == [str(i) for i in range(1, len(nets) + 1)],
                "pins",
            )
    _need(found == parts.keys(), "missing_reference")


def _permitted(old, edits):
    """Patch only the quoted numeric atom following each template Reference.

    The v47 generator emits Reference and Value adjacently, on the same line
    in the sheet, and separated by one LF on the PCB. Both full syntax trees
    must also bind that exact value to the expected UUID and component.
    """
    for edit in edits:
        start = f'(property "Reference" "{edit["ref"]}" '.encode()
        pattern = re.escape(start) + rb'[^\r\n]{1,256}?\n?\(property "Value" "([0-9]+k)"'
        hits = list(re.finditer(pattern, old))
        _need(len(hits) == 1 and hits[0].group(1) == f"{edit['before_k']}k".encode(), "template")
        a, b = hits[0].span(1)
        old = old[:a] + f"{edit['after_k']}k".encode() + old[b:]
    return old


def _review(job, before, after, active):
    _need(type(job) is str and job in JOBS, "job")
    _need(type(active) is int and 0 <= active < len(JOBS[job]), "active")
    sch, pcb = _paths(before, after)
    allowed = {_PLAN, _BILL, sch, pcb}
    changed = {k for k in before if before[k] != after[k]}
    _need(changed <= allowed, "unrelated_file")
    left, right = (_channels(job, files[_PLAN]) for files in (before, after))
    expected = left.copy()
    expected[active] = left[active] | {key: right[active][key] for key in _FIELDS}
    _need(canonical(expected) == canonical(right), "channel_scope")
    edits = [
        {
            "ref": f"R{701 + 2 * active + j}",
            "field": key,
            "before_k": left[active][key],
            "after_k": right[active][key],
        }
        for j, key in enumerate(_FIELDS)
        if left[active][key] != right[active][key]
    ]
    _need(changed == (allowed if edits else set()), "incomplete_sync")
    for files, channels in ((before, left), (after, right)):
        parts = _parts(job, channels)
        _need(files[_BILL] == _bill(parts), "bill")
        _bindings(files[sch], parts, pcb=False)
        _bindings(files[pcb], parts, pcb=True)
        if not edits:
            break
    for path in (sch, pcb):
        _need(
            _permitted(before[path], edits) == after[path],
            "pcb_bytes" if path == pcb else "schematic_bytes",
        )
    files = [
        {
            "path": path,
            "before_sha256": sha256(before[path]).hexdigest(),
            "after_sha256": sha256(after[path]).hexdigest(),
            "refs": [e["ref"] for e in edits],
        }
        for path in sorted(changed)
    ]
    return {
        "passed": True,
        "status": "changed" if edits else "unchanged",
        "issue": None,
        "changes": edits,
        "files": files,
    }


def inspect(job: str, before: dict[str, bytes], after: dict[str, bytes], active: int) -> dict:
    """Allow zero, one or two resistor changes in the zero-based active channel.

    A passing no-op is useful for an external timing-only revision. Authenticate
    the instrument configuration separately, outside both KiCad snapshots.
    """
    try:
        return _review(job, before, after, active)
    except _Denied as exc:
        issue = str(exc)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
        ExpectSExp,
        ExpectClosingBracket,
        ExpectNothing,
        AssertionError,
    ):
        issue = "invalid_export"
    return {"passed": False, "status": "rejected", "issue": issue, "changes": [], "files": []}
