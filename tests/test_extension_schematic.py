"""Pure schematic compiler checks. The fixture contains no upstream drawing."""

from collections import Counter, defaultdict

import pytest
from sexpdata import loads

from copperloop.board import child, children
from copperloop.extension import schema, schematic


def _template(ref, kind, count):
    props = " ".join(
        f'(property "{k}" "{v}" (at 0 0 0) (effects (font (size 1 1))))'
        for k, v in (("Reference", ref), ("Value", "stub"), ("Footprint", "unused"))
    )
    pins = " ".join(f'(pin "{i}" (uuid "old-{ref}-{i}"))' for i in range(1, count + 1))
    return f'''(symbol (lib_id "{kind}") (at 0 0 0) (uuid "old-{ref}") {props} {pins}
                (instances (project "sample" (path "/page" (reference "{ref}") (unit 1)))))'''


@pytest.fixture
def source():
    base = '(kicad_sch (paper "A3") (text "old annotation" (at 1 1 0))\r\n'
    for ref, kind, count in (
        ("R8", "PPG:R", 2),
        ("C5", "PPG:C", 2),
        ("TP1", "PPG:TestPoint", 1),
        ("#PWR11", "power:GND", 1),
    ):
        base += _template(ref, kind, count) + "\r\n"
    return (base + ")\r\n").encode()


def _connections(additions):
    graph = defaultdict(set)
    endpoints = Counter()
    names = {}
    pins = {}
    ids = set()
    for entry in additions:
        key = child(entry, "uuid")[1]
        assert key not in ids
        ids.add(key)
        kind = str(entry[0])
        if kind == "wire":
            a, b = (tuple(xy[1:]) for xy in children(child(entry, "pts"), "xy"))
            graph[a].add(b)
            graph[b].add(a)
            endpoints.update([a, b])
        elif kind == "symbol":
            ref = children(entry, "property")[0][2]
            assert key == schema.uid("symbol", ref)
            path = child(child(child(entry, "instances"), "project"), "path")
            assert child(path, "reference")[1] == ref
            x, y, angle = child(entry, "at")[1:]
            assert 18 < x < 255 and 190 < y < 285
            if ref.startswith("#"):
                names[x, y] = "GND"
            elif ref == "TP101":
                pins[ref] = [(x, y)]
            else:
                pts = [(x, round(y + dy, 2)) for dy in (-3.81, 3.81)]
                pins[ref] = pts if angle == 0 else pts[::-1]
                field = children(entry, "property")[0]
                alignment = str(child(child(field, "effects"), "justify")[1])
                assert alignment == ("left" if angle == 0 else "right")
        elif kind == "label":
            names[tuple(child(entry, "at")[1:3])] = "/" + entry[1]
    junctions = {
        tuple(child(entry, "at")[1:]) for entry in additions if str(entry[0]) == "junction"
    }
    assert junctions == {point for point, n in endpoints.items() if n == 3}
    lookup = {}
    for start, name in names.items():
        todo = [start]
        while todo:
            point = todo.pop()
            if point not in lookup:
                lookup[point] = name
                todo.extend(graph[point])
            assert lookup[point] == name
    return {ref: [lookup[p] for p in points] for ref, points in pins.items()}


@pytest.mark.parametrize(
    "nets",
    [
        [("/MON", "/LED_PWM")],
        [("/LED_PWM", "/MON"), ("/MON", "GND")],
        [
            ("/T1", "/LED_PWM"),
            ("/MON", "/T1"),
            ("GND", "/MON"),
            ("/T1", "GND"),
            ("/LED_PWM", "GND"),
        ],
        [("/LED_PWM", "/T1"), ("/T1", "/T2"), ("/T2", "/T3"), ("/T3", "/T4"), ("/T4", "/MON")],
    ],
)
def test_add_preserves_bytes_and_exact_pin_order_across_crossings(source, nets):
    parts = []
    for i, pair in enumerate(nets):
        template = schema.SAMPLE_PARTS[i % 2]
        parts.append(template | dict(ref=f"{template['ref'][0]}10{i + 1}", nets=list(pair)))
    parts.append(schema.SAMPLE_PARTS[-1])
    raw = schematic.add(source, parts, [])
    assert raw.startswith(source[:-3]) and raw.endswith(b")\r\n")
    assert raw == schematic.add(source, parts[::-1], [{}])
    previous = loads(source.decode())
    current = loads(raw.decode())
    assert current[: len(previous)] == previous
    changes = current[len(previous) :]
    assert _connections(changes) == {p["ref"]: p["nets"] for p in parts}
    for obj in children(current, "symbol")[4:]:
        props = {p[1]: p[2] for p in children(obj, "property")}
        ref = props["Reference"]
        if not ref.startswith("#"):
            assert props["Footprint"] == schema.footprint(ref)
    with pytest.raises(ValueError):
        schematic.add(raw, parts, [])


@pytest.mark.parametrize(
    "bad",
    [
        {"ref": "R8"},
        {"ref": "R106"},
        {"nets": ["/T1", "/T1"]},
        {"nets": ["/LED_PWM", "/GND"]},
        {"nets": ["GND"]},
        {"value": 'malformed") (wire ('},
    ],
)
def test_bad_logical_parts_are_rejected(source, bad):
    parts = schema.SAMPLE_PARTS.copy()
    parts[0] = parts[0] | bad
    with pytest.raises(ValueError):
        schematic.add(source, parts, [])


def test_port_template_and_count_are_required(source):
    r, c, tp = schema.SAMPLE_PARTS
    for parts in ([r, c], [tp], [r, c, r, tp], [r, tp | {"nets": ["GND"]}]):
        with pytest.raises(ValueError):
            schematic.add(source, parts, [])
    with pytest.raises(ValueError):
        schematic.add(source.replace(b"PPG:TestPoint", b"Other:Stub"), [r, c, tp], [])
