"""Specify the complete paired roster before calling the participant or grader."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, parse
from ..engineering import exercise, review
from ..replacement import assembly
from ..revision import core
from ..suite.pack import require

EXTRA = {
    "P01": ("bend", "capacitor", "missing", "two_gaps"),
    "K01": ("format", "first_lot", "last_lot", "both_lots"),
}
ROSTER = {k: (*v, *EXTRA[k]) for k, v in exercise.DRAFTS.items()}


def stress(task, name, original):
    require(name in EXTRA[task], "unknown_variant")
    if task == "P01":
        patch = parse(original["patch.json"])
        wire = patch["tracks"][0]
        require(wire["points"] == [[8, 8], [8, 16], [18, 16], [18, 18]], "unexpected_route")
        wire["points"] = [[8, 8], [8, 15], [18, 15], [18, 18]]
        if name == "capacitor":
            patch["bom"]["C3"] = "100n"
        if name in ("missing", "two_gaps"):
            patch["tracks"].pop()
        if name == "two_gaps":
            patch["tracks"].pop()
        return {"patch.json": canonical(patch)}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        core._write_snapshot(root / "read", original)
        order, _ = assembly.read(root / "read")
        order = deepcopy(order)
        for lot in ("L01", "L03"):
            if (
                name == "both_lots"
                or (name == "first_lot" and lot == "L01")
                or (name == "last_lot" and lot == "L03")
            ):
                order[lot][1] = (order[lot][1] + 180) % 360
        out = root / "write"
        out.mkdir()
        assembly.write(out, dict(reversed(order.items())))
        return {f: data.replace(b"\n", b"\r\n") for f, data in review.files(out).items()}


def retained(task, draft, final):
    if task == "P01":
        old = parse(draft["patch.json"]).get("tracks", [])
        new = parse(final["patch.json"]).get("tracks", [])
        return old == new[: len(old)]

    def format_of(raw):
        return [
            (line.split(b",", 1)[0], line[len(line.rstrip(b"\r\n")) :])
            for line in raw.splitlines(keepends=True)
        ]

    return all(format_of(draft[f]) == format_of(final[f]) for f in assembly.FILES)
