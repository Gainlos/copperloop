"""Small, self-contained reviewer for the four public receiver controls."""

import json
from hashlib import sha256
from pathlib import Path

from ..receivers.spec import BOARDS
from .view import MODES, POLICIES


def render(archive, output, result):
    raw = (archive / "sessions.jsonl").read_bytes()
    if sha256(raw).hexdigest() != result["sessions_sha256"]:
        raise ValueError("sessions_changed")
    data = {
        "projects": {k: b.family for k, b in BOARDS.items()},
        "modes": MODES,
        "arms": POLICIES,
        "summary": result,
        "records": [
            {k: r[k] for k in ("summary", "events") if k in r}
            for r in map(json.loads, raw.splitlines())
        ],
    }
    content = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    template = Path(__file__).with_name("viewer.html").read_text("utf8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as f:
        f.write(template.replace("__SESSION_DATA__", content))
