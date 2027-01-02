"""Read back a participant's saved changes and predict electrical requirements in isolation."""

import hashlib
import itertools
import json
import runpy
import sys
from pathlib import Path

public = runpy.run_path(str(Path(__file__).with_name("receiver.py")))


def inspect(folder, mode):
    if mode not in ("typical", "full"):
        raise ValueError("Unknown self-check")
    (path,) = (folder / "project").glob("*.kicad_pcb")
    brief = json.loads((folder / "requirements.json").read_bytes())
    ports = public["recover"](path.read_text(encoding="utf8"), brief)
    raw = (folder / "changes.json").read_bytes()
    parts = {}
    for port in ports:
        for role in ("series_R", "shunt_R", "shunt_C"):
            if role in port["bindings"]:
                ref, old = port["bindings"][role]
                parts[ref] = old
    changes = json.loads(raw)
    if not changes.keys() <= parts.keys():
        raise ValueError("Unknown part")
    parts.update(changes)
    conditions = ["nominal"]
    if mode == "full":
        conditions.extend("".join(x) for x in itertools.product("-+", repeat=len(parts)))
    rows = []
    failures = 0
    for scene in brief["scenarios"]:
        for corner in conditions:
            scales = {ref: 1 for ref in parts}
            if corner != "nominal":
                for ref, sign in zip(parts, corner, strict=True):
                    scales[ref] += (1 if sign == "+" else -1) * brief["tolerances"][ref[0]]
            for test in scene["checks"]:
                predicted = {"isupply": 0.0}
                for port in ports:
                    devices = {
                        key: brief["stock_si"][key][parts[ref]] * scales[ref]
                        for key, (ref, _) in port["bindings"].items()
                    }
                    top = devices["series_R"]
                    voltage, drive = public["voltage"](
                        scene, top, devices["shunt_R"], devices.get("shunt_C"), test["us"]
                    )
                    predicted[port["signal"]] = voltage
                    predicted["isupply"] += (drive - voltage) / top
                value = predicted[test["signal"]]
                failures += int(not test["low"] <= value <= test["high"])
                rows.append([scene["key"], corner, test["signal"], test["us"], value])
    return dict(
        mode=mode,
        submission_sha256=hashlib.sha256(raw).hexdigest(),
        choices=parts,
        order=list(parts),
        failed=failures,
        readings=rows,
    )


if __name__ == "__main__":
    print(json.dumps(inspect(Path.cwd(), sys.argv[1]), allow_nan=False, separators=(",", ":")))
