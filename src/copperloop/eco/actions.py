"""Measurements available to the planner and exact semantics of each per-net edit."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sexpdata import dumps
from shapely import LineString, union_all

from ..board import child, children, read_board
from ..placement.board import footprint, move
from ..planning.geometry import net, pads
from ..real.sources import copy_rules
from ..routing.board import Scene
from ..routing.search import NoPath, Policy, solve
from .verifier import grade

LIMIT = 3
PROTOCOL = "eco-agent-0.7.1"


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    net: str = Field(min_length=1, max_length=128)
    action: Literal["keep", "extend", "reroute"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edits: list[Edit] = Field(default_factory=list, max_length=2)
    review_net: str | None = Field(default=None, min_length=1, max_length=128)

    def check(self, order):
        if self.review_net is not None:
            if self.edits or self.review_net not in order.nets:
                raise ValueError("For review, provide one target net and no edits.")
        elif sorted(e.net for e in self.edits) != sorted(order.nets):
            raise ValueError("Specify one edit per target net, using the exact names.")


def metal(track):
    return LineString([child(track, k)[1:] for k in ("start", "end")])


def extend(tracks, old, new):
    """Extend a collinear terminal in its original direction, keeping the other end."""
    from copy import deepcopy

    for track in tracks:
        for a, b in (("start", "end"), ("end", "start")):
            if tuple(child(track, a)[1:]) != old:
                continue
            start = child(track, b)[1:]
            if LineString([start, new]).covers(LineString([start, old])):
                result = deepcopy(tracks)
                child(result[tracks.index(track)], a)[1:] = new
                return result
    return None


def copper(board, name):
    return [t for t in children(board, "segment") if net(t) == name]


def terminal(board, order, name):
    return next(
        (xy, shape)
        for p, xy, shape, _ in pads(footprint(board, order.target.ref))
        if net(p) == name
    )


def observe(board, order):
    """Pad envelopes and old copper only. No control outcomes or proposed routes."""
    moved = move(board, order.placement, order.plan)
    nets = {}
    for name in order.nets:
        old, _ = terminal(board, order, name)
        new, shape = terminal(moved, order, name)
        tracks = copper(board, name)
        trace = union_all([metal(t).buffer(child(t, "width")[1] / 2) for t in tracks])
        nets[name] = dict(
            pad_before=list(old),
            pad_after=list(new),
            bounds_after=list(shape.bounds),
            gap_mm=round(shape.distance(trace), 8),
            segments=[
                dict(uuid=child(t, "uuid")[1], start=child(t, "start")[1:], end=child(t, "end")[1:])
                for t in tracks
            ],
        )
    return dict(**brief(order), nets=nets)


def brief(order):
    public = order.public()
    return {
        k: public[k]
        for k in (
            "prompt",
            "window",
            "width",
            "clearance_mm",
            "outside_limit",
            "locked_segment",
            "frozen_net",
        )
    }


def apply(board, order, decision):
    """Start fresh every time. Never substitute another operation on a failed edit."""
    decision.check(order)
    if decision.review_net:
        return board, None
    moved = move(board, order.placement, order.plan)
    root = [board[0], *(o for o in moved[1:] if str(o[0]) != "segment" or net(o) not in order.nets)]
    routes = {c.signal: c for c in order.routes}
    for edit in decision.edits:
        if edit.action == "reroute":
            continue
        tracks = copper(board, edit.net)
        if edit.action == "extend":
            old, _ = terminal(board, order, edit.net)
            new, _ = terminal(moved, order, edit.net)
            tracks = extend(tracks, old, new)
            if not tracks:
                return None, f"No collinear extension on {edit.net}"
        root.extend(tracks)
    for edit in decision.edits:
        if edit.action == "reroute":
            c = routes[edit.net]
            scene = Scene(root, c)
            try:
                solve(scene, Policy(order=sorted(scene.pins))).append_to(root, c)
            except NoPath:
                return None, f"No A* path on {edit.net}"
    return root, None


def measure(before, order, decision, folder):
    folder.mkdir()
    board = read_board(before)
    proposed, issue = apply(board, order, decision)
    result = None
    if proposed is not None:
        path = folder / "submission.kicad_pcb"
        if decision.review_net:
            path.write_bytes(before.read_bytes())
        else:
            path.write_text(dumps(proposed) + "\n", encoding="utf-8")
        copy_rules(before, path)
        result = grade(order, before, path, folder, decision.review_net)
    return dict(decision=decision.model_dump(mode="json"), issue=issue, grade=result)


def passed(attempt):
    return bool(attempt["grade"] and attempt["grade"]["passed"])


def validate(order, attempts, decision):
    decision.check(order)
    if len(attempts) >= LIMIT or (attempts and passed(attempts[-1])):
        raise ValueError("No submissions remaining")
    if any(a["decision"] == decision.model_dump(mode="json") for a in attempts):
        raise ValueError("Choose a different decision after a failure.")


def feedback(attempt, remaining):
    info = dict(passed=passed(attempt), remaining=remaining, issue=attempt["issue"])
    g = attempt["grade"]
    if g is not None:
        info.update(
            failed=[k for k, v in g["checks"].items() if not v],
            disconnected=[n for n, r in g["routes"].items() if not r["connected"]],
            errors=g["errors"],
            unconnected=g["unconnected"],
            outside_mm2=g["outside_mm2"],
            score=g["score"],
        )
    return info
