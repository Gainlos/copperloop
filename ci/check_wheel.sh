#!/usr/bin/env bash
# Smoke-test the installed artifact outside the checkout, without provider access.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
wheel="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$root"
UV_PROJECT_ENVIRONMENT="$tmp/venv" uv sync --frozen --no-dev --no-install-project
uv pip install --no-deps --python "$tmp/venv/bin/python" "$wheel"
cd "$tmp"
unset PYTHONPATH
cli="$tmp/venv/bin/copperloop"
"$cli" --version | grep -Fx 'copperloop 1.0.0'
"$cli" eval schema > schema.json
"$cli" eval check "$root/docs/evaluation/v1/controls.json" > coverage.json
"$cli" eval report "$root/docs/evaluation/v1/controls.json" --out controls.html
"$cli" eval plan --profile paired --case H2 --out local
"$tmp/venv/bin/python" - <<'PY'
import json
from pathlib import Path

import copperloop
from jsonschema import Draft202012Validator

assert Path(copperloop.__file__).resolve().is_relative_to(Path("venv").resolve())
Draft202012Validator.check_schema(json.loads(Path("schema.json").read_bytes()))
overview = json.loads(Path("coverage.json").read_bytes())["overview"]
assert overview["observed"] == 36 and overview["complete"]
assert not json.loads(Path("local/plan.json").read_bytes())["models"]
assert "__EVAL_DATA__" not in Path("controls.html").read_text(encoding="utf-8")
PY
