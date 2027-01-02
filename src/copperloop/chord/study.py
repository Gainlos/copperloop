"""Freeze single-pair controls. Do not count firmware choices as additional boards."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import assembly, build, decoder, matrix, native, router

ARMS = ("bare", "fixed", "dual", "single")
MODULES = (
    "matrix",
    "spice",
    "assembly",
    "build",
    "contact",
    "decoder",
    "native",
    "physical",
    "router",
    "study",
    "symbols",
    "verdict",
    "../transferlab/readback",
    "../transferlab/isolation",
)


def pin(data):
    return digest(canonical(data))


def policy(folder):
    root = Path(__file__).parent
    return dict(
        version="chord-1",
        modules={k: digest((root / (k + ".py")).read_bytes()) for k in MODULES},
        image=core._read_record(folder.parent / "v68" / "protocol.json")["image"],
        plan=digest((folder / "PLAN.md").read_bytes()),
        pairs=list(map(list, matrix.pairs())),
        arms=list(ARMS),
        hardware_limit=2,
        actions=pin(native.all_inputs()),
        controls=["reversed", "open", "bom", "decoder"],
        batch_sizes=list(map(len, native.batches())),
    )


def hardware(slots, diodes):
    wires = router.route(assembly.plan(slots, diodes)[3])
    return assembly.emit(slots, diodes, wires)


def kit():
    panels = {}
    memo = {}
    rows = {}

    def request(slots, diodes):
        ident = pin([slots, diodes])
        if ident not in memo:
            files = hardware(slots, diodes)
            board = fingerprint(files)
            panels[board] = files
            memo[ident] = board
        return memo[ident]

    for pair in matrix.pairs():
        actions = matrix.actions(pair)
        for arm in ARMS:
            slots, diodes = build.design(pair, arm)
            key = f"{pair[0]}{pair[1]}-{arm}"
            rows[key] = dict(
                arm=arm,
                pair=list(pair),
                board=request(slots, diodes),
                table=decoder.synthesize(slots, diodes, actions),
            )
    pair = (0, 1)
    origin = rows["01-single"]
    ctrl = dict(decoder={**origin, "table": [decoder.INVALID] * 512})
    slots, diodes = matrix.strong(pair)
    reversed_board = request(slots, [-k for k in diodes])
    ctrl["reversed"] = dict(origin, board=reversed_board)
    for name in ("open", "bom"):
        files = panels[origin["board"]].copy()
        if name == "open":
            k = assembly.PATHS["pcb"]
            lines = files[k].splitlines(keepends=True)
            del lines[next(i for i, line in enumerate(lines) if line.startswith(b"(segment"))]
            files[k] = b"".join(lines)
        else:
            files["bom.csv"] = panels[rows["01-bare"]["board"]]["bom.csv"]
        board = fingerprint(files)
        panels[board] = files
        ctrl[name] = dict(origin, board=board)
    return panels, rows, ctrl


def execute(files, image):
    return isolation.execute(
        "copperloop.chord.native", image, build.base(), files, "keyboard", "controlled", 240
    )


def run(folder, out):
    config = policy(folder)
    need(config == core._read_record(folder / "protocol.json"), "chord_policy")
    core._fresh(out, (folder.parent,))
    out.mkdir(parents=True)
    panels, rows, controls = kit()
    core._write_record(out / "protocol.json", config)
    core._write_record(out / "assignments.json", dict(rows=rows, controls=controls))

    def measure(board):
        result = execute(panels[board], config["image"])
        core._write_record(out / (board + ".json"), result)
        print(
            board[:12],
            result["status"],
            result.get("issue") or result.get("physical", {}).get("issue"),
            flush=True,
        )
        return board, result

    with ThreadPoolExecutor(3) as pool:
        records = dict(pool.map(measure, panels))
    need(config == policy(folder), "program_change")
    data = dict(
        policy=pin(config), assignments=pin(dict(rows=rows, controls=controls)), records=records
    )
    core._write_record(out / "measurements.json", data)
    return data
