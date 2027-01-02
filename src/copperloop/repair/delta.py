"""Compare saved candidate bytes to the declared local change set after reinspection."""

from ..blind.workorder import parse
from .indicator import _affected


def verify(source, candidate, before, after, edit):
    actual = []
    if edit.method == "revise_order":
        orders = {k: (v["sku"], v["clockwise_deg"]) for k, v in before["lots"].items()}
        eligible = _affected(orders, before["issues"])
        for key in sorted(orders):
            for field in ("sku", "clockwise_deg"):
                old = before["lots"][key][field]
                new = after["lots"][key][field]
                if old != new:
                    if key not in eligible:
                        raise ValueError("unrelated_lot_changed")
                    actual.append(dict(path=f"{key}.{field}", before=old, after=new))
    else:
        old, new = (parse(files["patch.json"]) for files in (source, candidate))
        if edit.method == "bridge_open":
            count = len(old["tracks"])
            track = new["tracks"][-1]
            if (
                old | {"tracks": [*old["tracks"], track]} != new
                or before["reports"]["opens"] != 1
                or track["net"] != edit.cost["net"]
                or len(track["points"]) > 3
            ):
                raise ValueError("unexpected_route_edit")
            actual.append(dict(path=f"tracks[{count}]", before=None, after=track))
        elif edit.method == "retune_passives":
            if old | {"bom": new["bom"]} != new:
                raise ValueError("unexpected_part_edit")
            for ref in ("R3", "C3"):
                a, b = old["bom"][ref], new["bom"][ref]
                if a != b:
                    actual.append(dict(path=f"bom.{ref}", before=a, after=b))
    if not actual or actual != edit.changes:
        raise ValueError("inconsistent_change_log")
