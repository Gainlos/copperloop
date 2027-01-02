"""Synthetic source fragments only. No source cache, MCP, project delivery or grader."""

import ast
import json
import math
from pathlib import Path

import jsonschema
import pytest
from shapely import Point

from copperloop.fieldwork import queries, search, values
from copperloop.transferlab.contract import JOBS

PULL = "CTL01-pull"
CC = "PWR10-cc"


def _board(job=PULL, *, x=25, sources=True, ground=True, extra="", overlap=False):
    vias = ""
    if sources:
        for i, port in enumerate(JOBS[job]):
            d = 0 if overlap else 4 * i
            vias += f'(via (at {x} {20 + d}) (size 0.6) (net "{port}"))'
    plane = ""
    if ground:
        plane = f"""(zone (layer "B.Cu") (net "GND")
            (filled_polygon (pts (xy {x - 15} 5) (xy {x + 15} 5)
                                 (xy {x + 15} 35) (xy {x - 15} 35))))"""
    return f"""(kicad_pcb
        (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
        (gr_rect (start {x - 15} 5) (end {x + 15} 35) (layer "Edge.Cuts"))
        (gr_text "private-marker" (layer "F.SilkS"))
        {vias} {plane} {extra})""".encode()


def _solve(job=PULL, *, pcb=None, **options):
    service = queries.Service(job, pcb or _board(job), **options)
    result = search.solve(service.ask)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert service.calls == result["queries"] == sum(result["calls"].values()) <= 32
    assert sum(result["work"].values()) == result["steps"] <= 131072
    assert result["pairs"] == 289
    assert (result["status"] == "proposed") == (result["channels"] is not None)
    return result


def _window(service, **overrides):
    return service.ask("window", dict(x=25, y=20, radius=12, offset=0) | overrides)


def test_participant_only_imports_pure_dependencies():
    for module in (search, values):
        tree = ast.parse(Path(module.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    assert node.level == 1 and node.module is None
                    assert [a.name for a in node.names] == ["values"]
                    continue
                modules = [node.module]
            else:
                continue
            assert {m.split(".")[0] for m in modules} <= {
                "math",
                "collections",
                "itertools",
                "dataclasses",
                "json",
                "numpy",
                "shapely",
            }


def test_query_schema_redaction_and_copy_boundaries():
    extra = """(via (at 26 20) (size 0.6) (net "private-marker"))
        (via (at 37 28) (size 0.7) (net "outside"))"""
    service = queries.Service(PULL, _board(extra=extra))
    cases = {
        "brief": {},
        "anchors": {"port": 0, "offset": 0},
        "window": dict(x=25, y=20, radius=4, offset=0),
    }
    assert cases.keys() == queries.SCHEMAS.keys() == queries.DESCRIPTIONS.keys()
    for name, args in cases.items():
        schema = queries.SCHEMAS[name]
        assert schema["additionalProperties"] is False and set(schema["required"]) == args.keys()
        jsonschema.validate(args, schema)
        reply = service.ask(name, args)
        raw = json.dumps(reply)
        for text in [
            "private-marker",
            "outside",
            PULL,
            JOBS[PULL][0],
            "channels",
            "score",
            "candidate",
            "origin",
        ]:
            assert text not in raw
        if name == "brief":
            reply["grid"].clear()
            reply["requirements"]["high"].clear()
        else:
            reply["rows"][0]["kind"] = "poison"
        assert json.dumps(service.ask(name, args)) == raw
    local = _window(service, radius=4)
    assert {r["port"] for r in local["rows"] if r["kind"] == "via"} == {0, None}
    assert len([r for r in local["rows"] if r["kind"] == "via"]) == 2


def test_strict_query_and_keepout_validation_charges_each_attempt():
    for invalid in (
        [0, 2, 3, 5],
        [2, 2, 2, 3],
        [1, 2, 3, True],
        [1, 2, 3, float("inf")],
        "x",
        [1, 2],
    ):
        with pytest.raises(ValueError, match="invalid_keepout"):
            queries.Service(PULL, _board(), keepout=invalid)
    with pytest.raises(ValueError, match="unknown_job"):
        queries.Service("not-a-job", _board())
    with pytest.raises(ValueError, match="invalid_source"):
        queries.Service(PULL, _board(), masked=1)
    service = queries.Service(PULL, _board())
    for tool, args in [
        ("brief", {"file": "local"}),
        ("read", {}),
        ("anchors", {"port": False, "offset": 0}),
        ("anchors", {"port": 1, "offset": 0}),
        ("anchors", {"port": 0, "offset": 1.0}),
        ("anchors", {"port": 0, "offset": -1}),
        ("window", {"x": 1}),
        ("brief", None),
    ]:
        with pytest.raises(ValueError):
            service.ask(tool, args)
    for fields in [
        {"x": "1"},
        {"y": True},
        {"radius": 0},
        {"radius": 15},
        {"y": math.nan},
        {"x": math.inf},
        {"offset": False},
        {"offset": 999999},
        {"extra": 0},
    ]:
        with pytest.raises(ValueError):
            _window(service, **fields)
    assert service.calls == 17
    for _ in range(15):
        service.ask("brief", {})
    with pytest.raises(ValueError, match="query_budget"):
        service.ask("brief", {})
    assert service.calls == 32


def test_many_anchors_and_polygon_chunks_page_without_gaps_under_byte_cap():
    segments = "".join(
        f'''(segment (start 21 {15 + i / 40}) (end 22 {15 + i / 40}) (width 0.2)
                       (layer "F.Cu") (net "{JOBS[PULL][0]}"))'''
        for i in range(90)
    )
    pts = " ".join(
        f"(xy {25 + 8 * math.cos(i * math.tau / 510)} {20 + 8 * math.sin(i * math.tau / 510)})"
        for i in range(510)
    )
    zone = f'(zone (layer "B.Cu") (net "GND") (filled_polygon (pts {pts})))'
    service = queries.Service(PULL, _board(extra=segments + zone, ground=False))

    def checked(name, **args):
        page = service.ask(name, args)
        compact = json.dumps(page, separators=(",", ":")).encode()
        escaped = json.dumps(json.dumps(page, indent=2)).encode()
        assert len(compact) + len(escaped) <= 32 * 1024 - 2048
        assert page["offset"] == args["offset"]
        return page

    anchors, _ = search._pages(checked, "anchors", port=0)
    assert len(anchors) == 91 and service.calls == 12
    features, coverage = search._pages(checked, "window", x=25, y=20, radius=12)
    assert service.calls > 13 and coverage == "features"
    assert sum(row["kind"] == "ground" for row in features) == 3
    assert sum(row["kind"] == "wire" for row in features) == 90
    (plane,) = [geom for row, geom in search._decode(features) if row["kind"] == "ground"]
    assert plane.area == pytest.approx(math.pi * 8**2, rel=0.00005)
    assert plane.covers(Point(25, 20)) and not plane.covers(Point(34, 20))


def test_holes_survive_ring_delta_encoding_and_bad_chunks_are_not_usable():
    geom = Point(20, 20).buffer(5).difference(Point(20, 20).buffer(1))
    meta = dict(shape="rings", layer="B.Cu", kind="ground", port=None)
    rows = queries._region([(geom, meta)], geom.envelope, False)
    ((_, decoded),) = search._decode(rows)
    assert not decoded.covers(Point(20, 20))
    assert decoded.covers(Point(22, 20))
    assert decoded.area == pytest.approx(geom.area, abs=1e-5)
    service = queries.Service(PULL, _board())

    def truncated(name, args):
        data = service.ask(name, args)
        if name == "window":
            data["rows"][0]["start"] = 1
        return data

    result = search.solve(truncated)
    assert result["status"] == "bad_ring" and result["channels"] is None


def test_translation_and_fixture_work_orders_control_the_plan():
    original = _solve()
    assert original == _solve()
    moved = _solve("PWR05-pull", pcb=_board("PWR05-pull", x=45))
    a, b = (result["channels"][0] for result in (original, moved))
    assert a["tap"] == [25, 20] and b["tap"] == [45, 20]
    assert b["origin"] == [a["origin"][0] + 20, *a["origin"][1:]]
    assert (a["series_k"], a["shunt_k"]) == (b["series_k"], b["shunt_k"])
    dual = _solve(CC)
    assert [c["tap"] for c in dual["channels"]] == [[25, 20], [25, 24]]
    assert dual["calls"]["anchors"] == 2
    # Suppress old copper so only the conflict between the two new leads
    # disqualifies this deliberately contradictory anchor assignment.
    coincident = _solve(CC, pcb=_board(CC, overlap=True), masked=True)
    assert coincident["status"] == "channel_conflict" and coincident["calls"]["window"] == 2


def test_geometry_ablation_and_local_keepout_can_change_or_block_search():
    full = _solve()
    c = full["channels"][0]
    x, y = search.place(c["origin"], 3.9, c["sign"])
    block = [x - 0.6, y - 0.6, x + 0.6, y + 0.6]
    revised = _solve(keepout=block)
    assert revised["status"] == "proposed"
    d = revised["channels"][0]
    xx, yy = search.place(d["origin"], 3.9, d["sign"])
    assert max(abs(xx - x), abs(yy - y)) > 1.35
    assert _solve(keepout=[10, 5, 40, 35])["status"] == "no_layout"
    hidden = _solve(masked=True, keepout=block)
    assert hidden == _solve(masked=True)
    assert hidden["coverage"] == "outline_only"
    assert _solve(pcb=_board(ground=False))["status"] == "no_ground_mask"
    assert _solve(pcb=_board(sources=False))["status"] == "no_anchors"


def test_front_copper_and_resistor_metadata_drive_new_via_search():
    net = JOBS[PULL][0]
    extra = f'''(segment (start 24 20) (end 26 20) (layer "F.Cu") (width 0.2) (net "{net}"))
        (footprint "Resistor_SMD:mock" (at 23 20 90)
            (pad "1" smd rect (at 0 1 90) (size 0.9 0.7) (layers "F.Cu") (net "{net}")))'''
    board = _board(extra=extra, sources=False)
    contacts = queries.Service(PULL, board).ask("anchors", dict(port=0, offset=0))
    assert contacts["rows"][0] == dict(kind="resistor_pad", layer="F.Cu", at=[24, 20])
    result = _solve(pcb=board)
    assert result["channels"][0]["via"] and result["work"]["taps"] == 61


def test_infeasible_parameters_and_search_limit_stop_without_a_partial_solution(monkeypatch):
    service = queries.Service(PULL, _board())

    def infeasible(name, args):
        assert name == "brief"
        return service.ask(name, args) | {"grid": [1]}

    refused = search.solve(infeasible)
    assert refused["status"] == "no_values" and refused["queries"] == refused["pairs"] == 1
    monkeypatch.setattr(search, "BUDGET", 1)
    limited = _solve()
    assert limited["status"] == "budget_exhausted" and limited["steps"] == 1


def test_request_limit_is_enforced_even_if_server_keeps_returning_pages():
    service = queries.Service(PULL, _board())
    calls = []

    def endless(name, args):
        calls.append(name)
        if name == "brief":
            return service.ask(name, args)
        return dict(offset=args["offset"], next_offset=args["offset"] + 1, rows=[{}], total=99999)

    limited = search.solve(endless)
    assert limited["status"] == "query_budget" and limited["queries"] == len(calls) == 32
    assert limited["channels"] is None


def test_bad_geometry_pages_never_fall_back_to_the_unobserved_control():
    for bad, expected in [
        ({"offset": 1}, "bad_page"),
        ({"total": -1}, "bad_page"),
        ({"next_offset": True}, "bad_page"),
        ({"coverage": "outline_only"}, "mixed_coverage"),
        ({"junk": "x" * 32768}, "bad_response"),
        ({"x": math.inf}, "bad_response"),
    ]:
        service = queries.Service(PULL, _board())

        def corrupt(name, args, service=service, bad=bad):
            result = service.ask(name, args)
            return result | bad if name == "window" else result

        result = search.solve(corrupt)
        assert result["channels"] is None and result["status"] == expected

    def failed_transport(name, args):
        raise TimeoutError

    with pytest.raises(TimeoutError):
        search.solve(failed_transport)
