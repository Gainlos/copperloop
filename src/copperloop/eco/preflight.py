"""Read-only geometric predicates over a public ECO observation, without the grader."""

from shapely import LineString, box, union_all


def forward_terminal(segment, before, after):
    """A straight terminal can grow only along the same ray, beyond its old end."""

    def nm(point):
        return tuple(round(x * 1_000_000) for x in point)

    old, new = nm(before), nm(after)
    a, b = nm(segment["start"]), nm(segment["end"])
    if old == a:
        a, b = b, a
    if old != b:
        return False
    ux, uy = b[0] - a[0], b[1] - a[1]
    dx, dy = new[0] - b[0], new[1] - b[1]
    return ux * dy == uy * dx and ux * dx + uy * dy > 0


def geometry(view):
    """Use the same rectangular pad envelopes and fixed-width tracks for every arm."""
    facts = {}
    for name, item in view["nets"].items():
        segments = item["segments"]
        pad = box(*item["bounds_after"])
        copper = union_all(
            [LineString([s["start"], s["end"]]).buffer(view["width"] / 2) for s in segments]
        )
        terminal = next(
            (s for s in segments if forward_terminal(s, item["pad_before"], item["pad_after"])),
            None,
        )
        lock = view["locked_segment"]
        facts[name] = dict(
            moved_pad_touches_old_copper=bool(pad.intersects(copper)),
            gap_mm=round(pad.distance(copper), 8),
            terminal_extends_straight=terminal is not None,
            extension_changes_locked_segment=terminal is not None and terminal["uuid"] == lock,
            contains_locked_segment=any(s["uuid"] == lock for s in segments),
            frozen=name == view["frozen_net"],
        )
    frozen = view["frozen_net"]
    return dict(
        nets=facts,
        frozen_pad_loses_contact=bool(frozen and not facts[frozen]["moved_pad_touches_old_copper"]),
    )


def conflicts(facts, decision):
    """Return conflicts without editing the proposal. Policy enforcement lives in guard."""
    nets = facts["nets"]
    review = decision["review_net"]
    if review:
        if not nets[review]["frozen"] or not facts["frozen_pad_loses_contact"]:
            return {review: ["unsupported_review"]}
        return {}
    issues = {}
    for edit in decision["edits"]:
        name, action = edit["net"], edit["action"]
        g = nets[name]
        errors = []
        if action == "keep" and not g["moved_pad_touches_old_copper"]:
            errors.append("no_contact")
        if action == "extend" and not g["terminal_extends_straight"]:
            errors.append("not_forward")
        if action != "keep" and g["frozen"]:
            errors.append("frozen_edit")
        if (action == "extend" and g["extension_changes_locked_segment"]) or (
            action == "reroute" and g["contains_locked_segment"]
        ):
            errors.append("locked_edit")
        if errors:
            issues[name] = errors
    return issues
