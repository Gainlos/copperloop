"""Four possible KiCad reports for the same broken junction in one negative control."""

from ..blind.workorder import canonical, digest, parse
from .contract import need, uid

KEY = "CTL01-pull/open"


def allowed(folder):
    """Every warning, position, UUID, violation type and severity remains committed."""
    record = parse((folder / "witness.json").read_bytes())
    diagnostic = record["diagnostic"]
    need(
        diagnostic
        == dict(
            description="Missing connection between items",
            severity="error",
            type="unconnected_items",
        )
        and set(record["fixed"]) == {"drc", "erc", "parity"},
        "unexpected_violation",
    )
    new = record["back"]
    need(new["item"]["uuid"] == uid("segment", 0, 0), "escape")
    reference = [79.175, 93]
    for line in [new, *record["front"]]:
        need(
            line["net"] == "Net-(U3-GPIO9)"
            and line["layer"] == ("B.Cu" if line is new else "F.Cu")
            and reference in [line["start"], line["end"]]
            and line["item"]["pos"] == dict(zip("xy", line["start"], strict=True)),
            "ambiguous_contact",
        )
    acceptable = {}
    for original in record["front"]:
        pair = [original["item"], new["item"]]
        for order in (pair, pair[::-1]):
            violation = digest(canonical(dict(diagnostic, items=order)))
            fingerprint = digest(canonical(dict(record["fixed"], opens=[violation])))
            acceptable[fingerprint] = [v["uuid"] for v in order]
    need(len(acceptable) == 4, "witness_count")
    return acceptable
