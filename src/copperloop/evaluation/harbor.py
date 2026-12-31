"""Export direct-geometry, one-shot tasks. Only an untrusted waypoint file crosses over."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ..eco.runner import write
from . import spatial
from .open_map import RULE, public
from .registry import prepare, registry, source_files

ORDER = """Repair the F.Cu signal described by /app/window.json. Use its 'brief' endpoints in
the given order. Write /app/submission.json with one field, for example
`{"waypoints":[[10.5,12],[10.5,14]]}`. Use zero to ten intermediate XY pairs, excluding
the endpoints. The verifier builds the actual KiCad board. All other copper stays locked.

Coordinates are absolute millimetres with y down. Stay in the window [left,top,right,bottom].
Use a simple horizontal, vertical and/or 45 degree path without vias, respecting the
length and gap limits. The initial path fails. Gap means summed centreline length outside
both terminal pads and connected B.Cu ground. Reference and blocked are arrays of polygons,
each an array of XY rings (exterior then holes). The latter estimates forbidden front trace
centre regions. Maps are simplified, so leave a margin. The actual board must pass native
KiCad design rules, connectivity, preservation and exact reference support gates.
"""


def bundle(task, dest, cache, *, legacy=False):
    rec = registry()[task]
    project = rec["spec"]["project"]
    source = rec["source"]
    source_files(project, source, cache)
    with TemporaryDirectory() as tmp:
        mapper = spatial.public if legacy else public
        view = mapper(prepare(task, Path(tmp), cache))
    dest.mkdir(parents=True)
    env = dest / "environment"
    env.mkdir()
    tests = dest / "tests"
    files = tests / "cache" / project / source["commit"]
    files.mkdir(parents=True)
    for key in source["files"]:
        name = Path(key).name
        (files / name).write_bytes((cache / project / source["commit"] / name).read_bytes())
    order = (
        ORDER
        if legacy
        else ORDER.replace("Maps are simplified", "Reference polygons are simplified")
        + "\n"
        + RULE
        + "\n"
    )
    (dest / "instruction.md").write_text(order, encoding="utf-8")
    (dest / "task.toml").write_text(
        f"""schema_version = "1.4"
artifacts = ["/app/submission.json"]

[task]
name = "copperloop/{task.lower()}"

[metadata]
category = "eda"
protocol = "one-shot-direct{"" if legacy else "-open-0.9.3"}"

[agent]
timeout_sec = 300.0

[environment]
cpus = 2
memory_mb = 2048

[verifier]
environment_mode = "separate"
timeout_sec = 180.0
""",
        encoding="utf-8",
    )
    # Docker Compose also enforces offline execution on hosts without Harbor's egress sidecar.
    for context in (env, tests):
        (context / "docker-compose.yaml").write_text(
            "services:\n  main:\n    network_mode: none\n", encoding="utf-8"
        )
    write(env / "window.json", view)
    (env / "Dockerfile").write_text(
        """FROM python:3.12-slim
WORKDIR /app
COPY window.json /app/
""",
        encoding="utf-8",
    )
    (tests / "Dockerfile").write_text(
        """FROM copperloop-kicad-smoke:090
USER root
COPY . /tests/
RUN chmod -R a+rX /tests && chmod +x /tests/test.sh
ENTRYPOINT []
CMD ["sleep", "infinity"]
""",
        encoding="utf-8",
    )
    script = tests / "test.sh"
    script.write_text(
        f"""#!/bin/sh
set -eu
mkdir -p /logs/verifier
printf '0\\n' > /logs/verifier/reward.txt
if [ ! -f /app/submission.json ] || [ -L /app/submission.json ]; then exit 0; fi
root=$(mktemp -d)
if copperloop eval grade {task} /app/submission.json --cache /tests/cache --out "$root/trial"; then
    printf '1\\n' > /logs/verifier/reward.txt
fi
if [ -f "$root/trial/result.json" ]; then
    cp "$root/trial/result.json" /logs/verifier/grade.json
fi
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
