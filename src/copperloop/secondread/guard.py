"""Bounded, pre-native preservation check for the v45 monitor extension.

Both inputs are inert snapshots. No file access, netlist assumptions, sidecar,
solution reconstruction or acceptance of native behavior occurs here.
"""

import re
from collections import Counter
from pathlib import PurePosixPath
from unicodedata import normalize

from copperloop.transferlab import board, schematic
from copperloop.transferlab.contract import JOBS

_BOM = "monitor-bom.csv"
_TOKEN = re.compile(rb'\s+|[()]|"(?:[^"\\]|\\.)*"|[^\s();"]+')
_DECIMAL = re.compile(rb"-?(?:0|[1-9][0-9]*)\.[0-9]+")
_UUID = re.compile(rb'"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"')
# Only vocabulary used by added v45 objects. In particular, no external model,
# embedded file, sheet, exception, rule, zone, keepout or board outline.
_COMMON = set(b"uuid at property effects font size hide justify pin".split())
_PCB = _COMMON | set(
    b"layer layers pad drill attr net path fp_line fp_rect fp_circle start end center fill "
    b"stroke width type thickness roundrect_rratio".split()
)
_SCH = _COMMON | set(
    b"lib_id unit exclude_from_sim in_bom on_board dnp instances project path reference "
    b"stroke width type pts xy diameter color shape".split()
)


class _Denied(ValueError):
    pass


def _require(ok, code):
    if not ok:
        raise _Denied(code)


def _tree(raw, tag):
    """Keep token spelling (including escapes), never coerce to binary floats."""
    raw.decode("utf-8")
    if b"\0" in raw:
        raise ValueError("invalid text")
    stack = [[]]
    pos = 0
    for match in _TOKEN.finditer(raw):
        if match.start() != pos or len(stack) > 96:
            raise ValueError("unsupported syntax")
        pos = match.end()
        token = match.group()
        if token == b"(":
            stack.append([])
        elif token == b")":
            if len(stack) <= 1:
                raise ValueError("unbalanced expression")
            item = tuple(stack.pop())
            stack[-1].append(item)
        elif not token.isspace():
            if b"." in token and _DECIMAL.fullmatch(token):
                token = token.rstrip(b"0").rstrip(b".")
            stack[-1].append(token)
    if pos != len(raw) or len(stack) != 1:
        raise ValueError("invalid expression")
    (root,) = stack[0]
    if not isinstance(root, tuple) or not root or root[0] != tag:
        raise ValueError("unexpected root")
    entries = root[2:] if tag == b"symbol" else root[1:]
    if any(not isinstance(r, tuple) or not r or type(r[0]) is not bytes for r in entries):
        raise ValueError("invalid object")
    return root


def _rows(root, tag):
    return [v for v in root[1:] if isinstance(v, tuple) and v and v[0] == tag]


def _one(root, tag):
    (row,) = _rows(root, tag)
    return row


def _walk(root):
    yield root
    for child in root[1:]:
        if isinstance(child, tuple):
            yield from _walk(child)


def _quoted(value):
    return b'"' + value.encode() + b'"'


def _scope(before, after, paths, libraries):
    _require(type(before) is dict and type(after) is dict, "snapshots")
    for snapshot in (before, after):
        _require(len(snapshot) <= 150, "file_count")
        seen = set()
        size = 0
        for name, raw in snapshot.items():
            _require(type(name) is str and type(raw) is bytes, "file_type")
            path = PurePosixPath(name)
            key = normalize("NFD", name).casefold()
            _require(
                path.parts
                and not path.is_absolute()
                and str(path) == name
                and ".." not in path.parts
                and not re.search(r"[\x00-\x1f:\\]", name)
                and key not in seen,
                "unsafe_path",
            )
            seen.add(key)
            size += len(raw)
        for name in seen:
            _require(not any(str(p) in seen for p in PurePosixPath(name).parents), "path_collision")
        _require(size <= 24 * 1024 * 1024, "snapshot_size")
    origin = PurePosixPath(paths["project"]).parent
    for key, ext in (("project", ".kicad_pro"), ("pcb", ".kicad_pcb"), ("schematic", ".kicad_sch")):
        name = paths[key]
        _require(
            name in before and name.endswith(ext) and PurePosixPath(name).parent == origin,
            "project",
        )
    tables = {str(origin / f"{kind}-lib-table"): kind for kind in ("sym", "fp")}
    local = {str(origin / k): v for k, v in libraries.items()}
    added = set(local) | {_BOM}
    _require(not added.intersection(before), "destination_collision")
    _require(set(after) == set(before) | set(tables) | added, "file_scope")
    return local, tables


def _table(old, new, kind):
    tag = f"{kind}_lib_table".encode()
    folder = "CopperLoop.pretty" if kind == "fp" else "CopperLoop.kicad_sym"
    prior = _tree(old, tag)[1:] if old is not None else ((b"version", b"7"),)
    _require(
        all(
            b"CopperLoop" not in field
            for row in prior
            for obj in _walk(row)
            for field in obj
            if type(field) is bytes
        ),
        "library_collision",
    )
    expected = (
        b"lib",
        (b"name", b'"CopperLoop"'),
        (b"type", b'"KiCad"'),
        (b"uri", _quoted("${KIPRJMOD}/" + folder)),
        (b"options", b'""'),
        (b"descr", b'""'),
    )
    _require(Counter(_tree(new, tag)[1:]) == Counter((*prior, expected)), "library_table")


def _embedded(old, new):
    prior, current = (_one(tree, b"lib_symbols") for tree in (old, new))
    templates = [_tree(schematic.symbol(k, True).encode(), b"symbol") for k in schematic.SYMS]
    _require(not {v[1] for v in prior[1:]} & {v[1] for v in templates}, "symbol_collision")
    _require(Counter(current[1:]) == Counter((*prior[1:], *templates)), "embedded_library")


def _extras(old, new, allow, supplied, kind):
    before = Counter(x for x in old[1:] if x[0] != b"lib_symbols" or kind != "schematic")
    after = Counter(x for x in new[1:] if x[0] != b"lib_symbols" or kind != "schematic")
    _require(before <= after, "changed_old_" + kind)
    added = list((after - before).elements())
    used = {v[1].strip(b'"').lower() for v in _walk(old) if v and v[0] == b"uuid"}
    for row in added:
        _require(row[0] in allow, "unexpected_" + kind)
        _require(len(_rows(row, b"uuid")) == 1, "missing_identity")
        for v in _walk(row):
            if v is row:
                continue
            _require(v and v[0] in supplied, "unexpected_nested_object")
            if v[0] == b"uuid":
                _require(
                    len(v) == 2 and _UUID.fullmatch(v[1]) and v[1][1:-1].lower() not in used,
                    "reused_identity",
                )
                used.add(v[1][1:-1].lower())
            if v[0] in (b"layer", b"layers"):
                _require(
                    all(
                        x
                        in (
                            b'"F.Cu"',
                            b'"B.Cu"',
                            b'"F.Fab"',
                            b'"B.Fab"',
                            b'"B.Mask"',
                            b'"B.Paste"',
                            b'"B.CrtYd"',
                            b'"B.SilkS"',
                        )
                        for x in v[1:]
                    ),
                    "unexpected_layer",
                )
    return added


def _devices(old, rows, channels, sch):
    expected = {}
    for i in range(channels):
        expected[_quoted(f"R{701 + 2 * i}")] = b'"CopperLoop:R0603"'
        expected[_quoted(f"R{702 + 2 * i}")] = b'"CopperLoop:R0603"'
        expected[_quoted(f"TP{701 + i}")] = b'"CopperLoop:TP15"'
        if sch:
            expected[_quoted(f"#PWR{701 + i}")] = b'"CopperLoop:GND"'
    prior = {
        p[2]
        for item in _rows(old, b"symbol" if sch else b"footprint")
        for p in _rows(item, b"property")
        if p[1] == b'"Reference"'
    }
    _require(not prior.intersection(expected), "existing_reference")
    links = {}
    if sch:
        projects = {v[1] for v in _walk(old) if v and v[0] == b"project"}
        sheet = b'"/' + _one(old, b"uuid")[1].strip(b'"') + b'"'
    for obj in rows:
        props = _rows(obj, b"property")
        fields = {p[1]: p[2] for p in props}
        _require(
            len(fields) == len(props)
            and set(fields)
            <= {b'"Reference"', b'"Value"', b'"Datasheet"', b'"Description"', b'"Footprint"'}
            and all(fields.get(n, b'""') == b'""' for n in (b'"Datasheet"', b'"Description"')),
            "instance_fields",
        )
        ref = fields.get(b'"Reference"')
        lib = _one(obj, b"lib_id")[1] if sch else obj[1]
        _require(ref in expected and lib == expected.pop(ref), "instance_reference")
        land = lib if lib != b'"CopperLoop:GND"' else b'""'
        _require(fields.get(b'"Footprint"', b'""') == (land if sch else b'""'), "instance_library")
        _require(
            re.fullmatch(rb'"[A-Za-z0-9_ .+-]{1,32}"', fields.get(b'"Value"', b"")), "unsafe_value"
        )
        if sch:
            project = _one(_one(obj, b"instances"), b"project")
            path = _one(project, b"path")
            _require(
                project[1] in projects
                and path[1] == sheet
                and _one(path, b"reference") == (b"reference", ref),
                "symbol_instance",
            )
            if land != b'""':
                links[ref] = b'"/' + _one(obj, b"uuid")[1][1:-1].lower() + b'"'
        else:
            path = _one(obj, b"path")
            _require(len(path) == 2, "footprint_path")
            links[ref] = path[1].lower()
    _require(not expected, "incomplete_instances")
    return links


def _check_schematic(before, after, sources):
    old, new = (_tree(raw, b"kicad_sch") for raw in (before, after))
    _embedded(old, new)
    labels = Counter()
    for i, net in enumerate(sources):
        labels[(b"label", _quoted(f"PROBE{i}"))] += 1
        labels[
            (b"label" if net.startswith("/") else b"global_label", _quoted(net.lstrip("/")))
        ] += 1 if net.startswith("/") else 2
    count = len(sources)
    added = _extras(
        old,
        new,
        {b"symbol", b"wire", b"junction", b"text", b"label", b"global_label"},
        _SCH,
        "schematic",
    )
    found = Counter((r[0], r[1]) for r in added if r[0] in (b"label", b"global_label"))
    _require(found == labels, "label_scope")
    tags = Counter(r[0] for r in added)
    _require(
        count <= tags[b"junction"] <= 2 * count
        and 5 * count <= tags[b"wire"] <= 7 * count
        and tags[b"text"] <= count,
        "drawing_scope",
    )
    titles = {_quoted(f"MONITOR  {i + 1}   /   {net.lstrip('/')}") for i, net in enumerate(sources)}
    _require(all(r[1] in titles for r in added if r[0] == b"text"), "unexpected_text")
    return _devices(old, [r for r in added if r[0] == b"symbol"], count, True)


def _check_pcb(before, after, sources):
    old, new = (_tree(raw, b"kicad_pcb") for raw in (before, after))
    added = _extras(old, new, {b"footprint", b"via", b"segment"}, _PCB, "pcb")
    count = len(sources)

    tags = Counter(r[0] for r in added)
    _require(tags[b"via"] <= count and 4 * count <= tags[b"segment"] <= 11 * count, "routing_scope")
    nets = {_quoted(v) for v in sources}
    nets.update(_quoted(f"/PROBE{i}") for i in range(count))
    for row in added:
        if row[0] != b"footprint":
            _require(_one(row, b"net")[1] in nets, "routing_net")
    return _devices(old, [r for r in added if r[0] == b"footprint"], count, False)


def inspect(before: dict[str, bytes], after: dict[str, bytes], paths: dict, job: str) -> dict:
    """Return stable reasons only. Passing does not authenticate a netlist or BOM."""
    checks = dict.fromkeys(
        ("files", "immutable", "library_tables", "libraries", "schematic", "pcb"), False
    )
    issues = []
    unresolved = False
    try:
        sources = JOBS[job]
        libraries = board.libraries() | schematic.libraries()
        local, tables = _scope(before, after, paths, libraries)
        checks["files"] = True
    except _Denied as exc:
        return dict(passed=False, checks=checks, issues=[str(exc)], unresolved=False)
    except (KeyError, TypeError, ValueError):
        return dict(passed=False, checks=checks, issues=["unsupported_project"], unresolved=True)
    writable = {paths["schematic"], paths["pcb"], *tables}
    checks["immutable"] = all(after[k] == v for k, v in before.items() if k not in writable)
    if not checks["immutable"]:
        issues.append("changed_immutable_file")
    checks["libraries"] = all(after[k] == v for k, v in local.items())
    if not checks["libraries"]:
        issues.append("changed_library")
    links = {}
    for key in ("library_tables", "schematic", "pcb"):
        try:
            if key == "library_tables":
                for name, kind in tables.items():
                    _table(before.get(name), after[name], kind)
            else:
                target = paths[key]
                fn = _check_pcb if key == "pcb" else _check_schematic
                links[key] = fn(before[target], after[target], sources)
            checks[key] = True
        except _Denied as exc:
            issues.append(str(exc))
        except (TypeError, ValueError, IndexError, AttributeError, RecursionError):
            issues.append("unsupported_" + key)
            unresolved = True
    if len(links) == 2 and links["schematic"] != links["pcb"]:
        issues.append("symbol_link")
        checks["pcb"] = False
    return dict(passed=all(checks.values()), checks=checks, issues=issues, unresolved=unresolved)
