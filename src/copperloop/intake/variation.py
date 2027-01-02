"""Non-scoring readback of unstable KiCad saves on development and reserve cases."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from sexpdata import Symbol, dumps, loads

from ..blind.workorder import canonical, digest
from ..board import kicad
from . import fetch


# Collapse UUID values for a diagnostic ONLY. The admission gate always compares
# original bytes. Geometry, connectivity and order are never rewritten for grading.
def without_ids(item):
    if not isinstance(item, list) or not item:
        return item
    if item[0] == Symbol("uuid"):
        return [item[0], "_"]
    return [without_ids(x) for x in item]


def contrast(a, b):
    left, right = [loads(text.decode("utf-8")) for text in (a, b)]
    if any(node[0] != Symbol("kicad_pcb") for node in (left, right)):
        raise ValueError("bad_board")

    def bag(root):
        return Counter((str(x[0]), digest(dumps(x).encode())) for x in root[1:])

    first, second = bag(left), bag(right)

    def delta(diff):
        groups = Counter()
        for (tag, _), n in diff.items():
            name = (
                tag
                if tag
                in {
                    "footprint",
                    "via",
                    "group",
                    "zone",
                    "segment",
                    "net",
                    "gr_text",
                    "gr_arc",
                    "gr_line",
                    "setup",
                    "layers",
                    "generator",
                    "version",
                    "property",
                    "embedded_files",
                    "gr_rect",
                    "gr_poly",
                    "gr_circle",
                    "dimension",
                }
                else "other"
            )
            groups[name] += n
        return dict(groups)

    return dict(
        raw_identical=a == b,
        parsed_identical=left == right,
        same_top_level_objects=first == second,
        ignoring_uuids_identical=without_ids(left) == without_ids(right),
        ignoring_uuids_same_objects=bag(without_ids(left)) == bag(without_ids(right)),
        removed=delta(first - second),
        added=delta(second - first),
    )


def produce(folder, entry, source):
    if entry["split"] == "holdout":
        raise ValueError("no_holdout_inspection")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for record in source["files"]:
            rel = record["path"]
            data = (folder / rel).read_bytes()
            fetch._verify(data, record)
            p = root / rel
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(data)
        board = root / entry["pcb"]
        sch = root / entry["schematic"]
        cwd = board.parent
        if kicad("version", cwd=root) != "10.0.8":
            raise RuntimeError("wrong_version")
        flags = ("--format", "json", "--severity-all", "-o")
        kicad("sch", "erc", *flags, "scan.erc.json", sch.name, cwd=cwd)
        kicad(
            "sch", "export", "netlist", "--format", "kicadxml", "-o", "scan.xml", sch.name, cwd=cwd
        )
        kicad(
            "pcb",
            "drc",
            "--refill-zones",
            "--save-board",
            "--schematic-parity",
            *flags,
            "scan.drc.json",
            board.name,
            cwd=cwd,
        )
        return board.read_bytes()


if __name__ == "__main__":
    import sys

    from ..blind.workorder import parse

    data = parse(sys.stdin.buffer.read(2_000_000))
    entry = data["entry"]
    snapshots = [produce(Path("/project"), entry, data["source"]) for _ in range(2)]
    print(
        canonical(
            dict(
                id=entry["id"], files=list(map(digest, snapshots)), comparison=contrast(*snapshots)
            )
        ).decode(),
        end="",
    )
