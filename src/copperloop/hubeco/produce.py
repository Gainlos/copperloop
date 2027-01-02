"""Generate a bounded file set from the pinned public environment."""

import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path


def firmware(data):
    raw = data["hub.c"].decode()
    changes = (
        ("SERVICE=1u<<13", "SERVICE=1u<<4"),
        ("divide-by-two sense on PB2.", "divide-by-two sense with PB5/PB6 window comparators."),
        ("in->adc[10]>=48 && in->adc[10]<=320", "(b & (1u<<5)) && (b & (1u<<6))"),
    )
    for a, b in changes:
        if raw.count(a) != 1:
            raise ValueError("firmware base")
        raw = raw.replace(a, b)
    return {"hub.c": raw.encode(), "hub.h": data["hub.h"]}


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import layout
    import traces

    ref = json.loads(Path("inputs.json").read_text())
    data = {
        k: (Path("/app/given") / k if k != "instruction.md" else Path(k)).read_bytes() for k in ref
    }
    if {k: hashlib.sha256(v).hexdigest() for k, v in data.items()} != ref:
        raise ValueError("input drift")
    result = layout.generate(
        data, firmware({k: Path(k).read_bytes() for k in ("hub.c", "hub.h")}), traces.route
    )
    if set(result) != set(layout.FILES):
        raise ValueError("delivery")
    with tarfile.open(mode="w|", fileobj=sys.stdout.buffer, format=tarfile.USTAR_FORMAT) as out:
        for name, raw in sorted(result.items()):
            member = tarfile.TarInfo(name)
            member.size = len(raw)
            member.mode = 0o644
            out.addfile(member, io.BytesIO(raw))


if __name__ == "__main__":
    main()
