"""Review a fixed dock revision and declared same-land capacitor substitutions.

The original snapshot is pinned by the caller. The check enforces the physical
land identifier and component-local edits. Qualifying an unfamiliar ordering
code against a component catalog is separate from this structural review.
"""

import csv
import io

import sexpdata as sx

from copperloop.docking import readback

_PCB, _SCH, _LIB = "dock.kicad_pcb", "dock.kicad_sch", "Dock.kicad_sym"
_CAPS = ("C2", "C3", "C4")
_LAND = "Capacitor_SMD:C_1206_3216Metric"
_NOTE = "C1-C4   22 uF    /    C5   1 uF    /    R1   0.2 ohm    /    R2, R3   4.7 kohm"


def _need(ok, issue):
    if not ok:
        raise ValueError(issue)


def _bom(raw):
    header, *rows = csv.reader(io.StringIO(raw.decode()), strict=True)
    _need(header == ["Reference", "MPN", "Quantity"], "bom_header")
    parts = {}
    for ref, mpn, qty in rows:
        _need(ref not in parts and qty == "1", "bom_row")
        parts[ref] = mpn
    return parts


def _nodes(owner, kind):
    return [node for node in owner if isinstance(node, list) and str(node[0]) == kind]


def _properties(node):
    fields = {}
    for prop in _nodes(node, "property"):
        _need(type(prop[1]) is str and prop[1] not in fields, "duplicate_property")
        fields[prop[1]] = prop
    return fields


def _objects(root, filename, ref):
    """Resolve the part in the board, sheet instance, cache and project library."""
    if filename in (_PCB, _SCH):
        kind = "footprint" if filename == _PCB else "symbol"
        (item,) = [x for x in _nodes(root, kind) if _properties(x)["Reference"][2] == ref]
        if filename == _PCB:
            _need(item[1] == _LAND, "board_land")
        else:
            (symbol,) = _nodes(item, "lib_id")
            _need(symbol[1] == "Dock:Bypass_" + ref, "symbol_identity")
        yield item
    if filename in (_SCH, _LIB):
        scope, prefix = root, ""
        if filename == _SCH:
            (scope,) = _nodes(root, "lib_symbols")
            prefix = "Dock:"
        (definition,) = [v for v in _nodes(scope, "symbol") if v[1] == prefix + "Bypass_" + ref]
        yield definition


def _restore(filename, before, after, original, declared):
    """Restore only the exact declared property tokens, then compare whole trees."""
    old, new = (sx.loads(raw.decode()) for raw in (before, after))
    removed = False
    if filename == _SCH and len(_nodes(new, "text")) < len(_nodes(old, "text")):
        (note,) = [v for v in _nodes(old, "text") if v[1] == _NOTE]
        old.remove(note)
        removed = True
    for ref in _CAPS:
        for obj in _objects(new, filename, ref):
            fields = _properties(obj)
            if filename != _PCB:
                _need(fields["Footprint"][2] == _LAND, "symbol_land")
            for label in ("Value", "MPN"):
                cell = fields[label]
                _need(type(cell[2]) is str and cell[2] == declared[ref], "part_mismatch")
                cell[2] = original[ref]
    restored = sx.dumps(new)
    _need(restored == sx.dumps(old), "unrelated_edit")
    return restored.encode(), removed


def verify(old: dict[str, bytes], new: dict[str, bytes], replacement: dict[str, str]) -> dict:
    """Return the actual edits and protected copper fingerprint, or raise ValueError."""
    try:
        _need(
            type(old) is dict
            and type(new) is dict
            and old.keys() == new.keys()
            and all(type(v) is bytes and v for files in (old, new) for v in files.values()),
            "file_set",
        )
        _need(
            all(old[p] == new[p] for p in old.keys() - {_PCB, _SCH, _LIB, "bom.csv"}),
            "protected_file",
        )
        _need(type(replacement) is dict and replacement and set(replacement) <= set(_CAPS), "scope")
        original = _bom(old["bom.csv"])
        incompatible = {v for k, v in original.items() if k not in (*_CAPS, "C1")}
        _need(
            all(
                type(v) is str
                and v
                and v == v.strip()
                and v.isprintable()
                and v not in incompatible
                for v in replacement.values()
            ),
            "part_number",
        )
        expected = original | replacement
        _need(list(_bom(new["bom.csv"]).items()) == list(expected.items()), "bom_mismatch")
        changes = {
            ref: dict(before=original[ref], after=expected[ref])
            for ref in _CAPS
            if original[ref] != expected[ref]
        }
        _need(changes, "no_change")
        restored = dict(new)
        restored["bom.csv"] = old["bom.csv"]
        note_removed = False
        for filename in (_PCB, _SCH, _LIB):
            restored[filename], removed = _restore(
                filename, old[filename], new[filename], original, expected
            )
            note_removed |= removed
        # Run the independent native-file reader on actual submitted geometry.
        evidence = readback.audit(restored)
        return dict(
            passed=True,
            changes=changes,
            copper_sha256=evidence["copper_sha256"],
            note_removed=note_removed,
        )
    except ValueError:
        raise
    except Exception:
        raise ValueError("malformed_revision") from None
