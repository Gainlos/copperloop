"""Six native mutations of a *known-good* transfer board, no generator replay.

Input is the trusted v45 development delivery, never an untrusted upload.  Match
the first cell by its native reference, and the protected load by its actual net.
Keep originals byte-for-byte outside the selected S-expression spans.
"""

import csv
import io
import re
from decimal import Decimal
from uuid import UUID, uuid5

from sexpdata import Symbol, loads

BOM = "monitor-bom.csv"
SERIES, SHUNT, PORT = "R701", "R702", "/PROBE0"
# A quoted parenthesis, escaped quote or S-expression comment is not a delimiter.
_LEX = re.compile(rb'"(?:[^"\\]++|\\.)*+"|;[^\r\n]*|[()"]', re.DOTALL)
_TAG = re.compile(rb"\(\s*([^\s()]+)")
_REFS = {SERIES, SHUNT, "R1", "R2", "R6", "R9"}


def _one(items, code):
    choices = list(items)
    if len(choices) != 1:
        raise ValueError(code)
    return choices[0]


def _forms(data, tags):
    """Return selected *direct* child expressions and their parsed fields."""
    depth = 0
    for token in _LEX.finditer(data):
        t = token[0]
        if t == b"(":
            if depth == 1:
                start = token.start()
            depth += 1
        elif t == b")":
            depth -= 1
            if depth == 1:
                tag = _TAG.match(data, start)
                if tag and tag[1] in tags:
                    raw = data[start : token.end()]
                    if tag[1] in {b"symbol", b"footprint"} and not any(
                        f'"{ref}"'.encode() in raw for ref in _REFS
                    ):
                        continue
                    if tag[1] == b"segment" and PORT.encode() not in raw:
                        continue
                    yield raw, loads(raw.decode("utf-8"))
            if depth < 0:
                raise ValueError("unbalanced_expression")
        elif t == b'"':
            raise ValueError("unterminated_quote")
    if depth:
        raise ValueError("unbalanced_expression")


def _fields(node, name):
    return (e for e in node if isinstance(e, list) and e and e[0] == Symbol(name))


def _field(node, name):
    return _one(_fields(node, name), f"missing_or_ambiguous_{name}")


def _prop(node, name):
    return _one((e[2] for e in _fields(node, "property") if e[1] == name), name)


def _index(doc, tag):
    result = {}
    for raw, node in _forms(doc, {tag}):
        ref = _prop(node, "Reference")
        if ref in _REFS:
            if ref in result:
                raise ValueError("duplicate_reference")
            result[ref] = raw, node
    if not {SERIES, SHUNT} <= result.keys():
        raise ValueError("cell_missing")
    return result


def _nets(fp):
    return {e[-1] for pad in _fields(fp, "pad") for e in _fields(pad, "net")}


def _replace(doc, before, after):
    if doc.count(before) != 1 or before == after:
        raise ValueError("missing_ambiguous_or_unchanged")
    return doc.replace(before, after, 1)


def _swap(doc, a, b):
    if doc.count(a) != 1 or doc.count(b) != 1:
        raise ValueError("ambiguous_order")
    if doc.index(a) > doc.index(b):
        a, b = b, a
    head, _, tail = doc.partition(a)
    middle, _, rest = tail.partition(b)
    return head + b + middle + a + rest


def _value(item, new):
    """Patch just the Value atom, retaining any other text containing that value."""
    raw = _one((src for src, p in _forms(item, {b"property"}) if p[1] == "Value"), "value_property")
    quoted = [t for t in _LEX.finditer(raw) if t[0].startswith(b'"')]
    token = quoted[1]
    return _replace(item, raw, raw[: token.start()] + f'"{new}"'.encode() + raw[token.end() :])


def _rename(doc, old):
    new = str(uuid5(UUID(old), "native-alternative"))
    if new.encode() in doc:
        raise ValueError("uuid_collision")
    return _replace(doc, old.encode(), new.encode())


def _split(pcb):
    """Bisect the longest probe branch exactly on KiCad's nanometre grid."""
    choices = []
    for raw, segment in _forms(pcb, {b"segment"}):
        if _field(segment, "net")[-1] != PORT:
            continue
        a, b = (
            tuple(Decimal(str(x)) for x in _field(segment, key)[1:3]) for key in ("start", "end")
        )
        if (a[0] == b[0]) == (a[1] == b[1]):
            continue
        mid = [(x + y) / 2 for x, y in zip(a, b, strict=True)]
        if any(v != v.quantize(Decimal("0.000001")) for v in mid):
            continue
        length = abs(a[0] - b[0]) + abs(a[1] - b[1])
        choices.append((length, raw, segment, mid))
    if not choices:
        raise ValueError("no_exact_split")
    _, raw, segment, mid = max(choices, key=lambda t: (t[0], t[1]))
    point = " ".join(f"{x:.6f}" for x in mid).encode()
    end, _ = _one(_forms(raw, {b"end"}), "end")
    start, _ = _one(_forms(raw, {b"start"}), "start")
    first = _replace(raw, end, b"(end " + point + b")")
    second = _replace(raw, start, b"(start " + point + b")")
    old = _field(segment, "uuid")[1]
    new = str(uuid5(UUID(old), "second-half"))
    if new.encode() in pcb:
        raise ValueError("uuid_collision")
    second = _replace(second, old.encode(), new.encode())
    return _replace(pcb, raw, first + b"\n" + second)


def _bill(data, *, swap=False, change=None):
    rows = list(csv.reader(io.StringIO(data.decode(), newline="")))
    header = rows[0]
    ix = header.index("reference")
    i, j = (
        _one((n for n, r in enumerate(rows[1:], 1) if r[ix] == ref), "bill_reference")
        for ref in (SERIES, SHUNT)
    )
    if change:
        col, value = change
        if rows[i][header.index(col)] == value:
            raise ValueError("bill_unchanged")
        rows[i][header.index(col)] = value
    if swap:
        rows[i], rows[j] = rows[j], rows[i]
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\r\n" if b"\r\n" in data else "\n").writerows(rows)
    return stream.getvalue().encode()


def generate(snapshot: dict[str, bytes], paths: dict[str, str]) -> dict[str, dict[str, bytes]]:
    """Map pair keys to six independent file dictionaries, without sidecar answers."""
    files = {k: v for k, v in snapshot.items() if k != "channels.json"}
    board, sheet = paths["pcb"], paths["schematic"]
    pcb, sch, bom = files[board], files[sheet], files[BOM]
    fps, symbols = _index(pcb, b"footprint"), _index(sch, b"symbol")
    series, series_sym = fps[SERIES][1], symbols[SERIES][1]
    if PORT not in _nets(series) or _nets(fps[SHUNT][1]) != {PORT, "GND"}:
        raise ValueError("monitor_nets")
    source = _one(_nets(series) - {PORT}, "input_net")
    old = _one(
        (ref for ref, (_, fp) in fps.items() if ref not in {SERIES, SHUNT} and source in _nets(fp)),
        "protected_load",
    )
    if old not in symbols or _prop(symbols[old][1], "Value") != _prop(fps[old][1], "Value"):
        raise ValueError("protected_load_mismatch")

    legacy = _prop(fps[old][1], "Value").casefold().replace("ω", "").replace(" ", "")
    old_nets = _nets(fps[old][1])
    cc = old in {"R1", "R2"}
    expected = {"5k1", "5.1k", "5100"} if cc else {"10k", "10000"}
    if legacy not in expected or len(old_nets) != 2 or ("GND" in old_nets) != cc:
        raise ValueError("unexpected_legacy_load")
    if _prop(series, "Value") != _prop(series_sym, "Value"):
        raise ValueError("series_mismatch")

    # First pair: re-key the linked symbol and footprint, preserving sheet identity.
    sym_id = _field(series_sym, "uuid")[1]
    if not _field(series, "path")[1].endswith("/" + sym_id):
        raise ValueError("broken_symbol_link")
    fp_id = _field(series, "uuid")[1]
    uuid_ok = files | {board: _rename(_rename(pcb, sym_id), fp_id), sheet: _rename(sch, sym_id)}
    # Change the same part on all three surfaces. Even ignoring the shunt, the
    # ratio at minimum load is <= 2/(2+2.2) for CC and <= 1/(1+2.2) for pull.
    bad_series = {}
    for key, items in ((board, fps), (sheet, symbols)):
        raw = items[SERIES][0]
        bad = _value(raw, "2200k")
        if key == board:
            bad = _rename(bad, fp_id)
        bad_series[key] = _replace(files[key], raw, _rename(bad, sym_id))

    # Second pair: reorder only like-kind items, and then omit one assembly part.
    order_ok = files | {
        board: _swap(pcb, fps[SERIES][0], fps[SHUNT][0]),
        sheet: _swap(sch, symbols[SERIES][0], symbols[SHUNT][0]),
        BOM: _bill(bom, swap=True),
    }

    # Third pair: no changes to copper coverage, then violate the legacy load.
    split_ok = files | {board: _split(pcb)}
    split_bad = split_ok.copy()
    for key, items in ((board, fps), (sheet, symbols)):
        raw = items[old][0]
        split_bad[key] = _replace(split_ok[key], raw, _value(raw, "100k"))

    return {
        "uuid_ok": uuid_ok,
        "uuid_bad": uuid_ok | bad_series | {BOM: _bill(bom, change=("value", "2200k"))},
        "order_ok": order_ok,
        "order_bad": order_ok | {BOM: _bill(order_ok[BOM], change=("populate", "no"))},
        "split_ok": split_ok,
        "split_bad": split_bad,
    }
