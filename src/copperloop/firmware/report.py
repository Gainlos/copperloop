"""Self-contained oscilloscope view of the verified controller archive."""

import json
from hashlib import sha256
from pathlib import Path

from ..design.audit import require
from . import audit, spec, study, waveform


def contents(archive, result):
    raw = (archive / "samples.json").read_bytes()
    require(sha256(raw).hexdigest() == result["samples_sha256"], "samples_changed")
    require(result["accepted"], "Only verified control traces can be displayed")
    data = json.loads(raw)
    rows = {}
    for row, record in zip(study.plan()["trials"], data["trials"], strict=True):
        if not row["control"]:
            continue
        hw = row["board"]
        waves = data["waves"][hw]
        _, events = audit._replay(row, record, waves)
        for i, event in enumerate(events):
            phase = event["phase_us"]
            trace = event["episode"]
            key = (hw, trace, event["load"], event["corner"], phase)
            count = len(waves[trace])
            channel = (i // len(spec.PHASES)) % count
            if key not in rows:
                y = waves[trace][channel]
                rows[key] = dict(
                    board=hw,
                    trace=trace,
                    load=event["load"],
                    corner=event["corner"],
                    phase=phase,
                    volts=[
                        round(v, 9)
                        for t, v in zip(waveform.TICKS, y, strict=True)
                        if t % spec.PERIOD == phase
                    ],
                    controllers={},
                )
            rows[key]["controllers"][row["controller"]] = dict(
                issues=event["issues"],
                ticks=event["ticks"],
            )
    return dict(
        spec=spec.public(),
        episodes=list(rows.values()),
        policies=spec.POLICIES,
        total_ticks=result["control_ticks"],
    )


def render(archive, output, result):
    data = contents(archive, result)
    template = Path(__file__).with_name("viewer.html").read_text(encoding="utf8")
    embedded = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as out:
        out.write(template.replace("__CONTROLLER_DATA__", embedded))
