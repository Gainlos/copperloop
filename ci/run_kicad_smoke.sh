#!/usr/bin/env bash
set -euo pipefail

# Shared local/CI entrypoint for the KiCad 10 physical return-path smoke gate.
# Fails closed if kicad-cli is missing, version does not match, or any test skips.

EXPECTED_KICAD_VERSION="${KICAD_EXPECTED_VERSION:-10.0.8}"

# Ensure no LLM/API credentials are present during offline physical verification.
unset OPENAI_API_KEY ANTHROPIC_API_KEY DEEPSEEK_API_KEY GEMINI_API_KEY OPENROUTER_API_KEY

# Ensure KiCad and pytest have writable config/cache directories even if /app is read-only.
export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-/tmp/.config}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-/tmp/.cache}"
mkdir -p "${XDG_CONFIG_HOME}" "${XDG_CACHE_HOME}"

if ! command -v kicad-cli >/dev/null 2>&1; then
  echo "ERROR: kicad-cli not found on PATH." >&2
  exit 1
fi

ACTUAL_KICAD_VERSION="$(kicad-cli version | tr -d '\r\n')"
echo "kicad-cli path: $(command -v kicad-cli)"
echo "kicad-cli version: ${ACTUAL_KICAD_VERSION} (expected: ${EXPECTED_KICAD_VERSION})"

case "${ACTUAL_KICAD_VERSION}" in
  "${EXPECTED_KICAD_VERSION}"|"${EXPECTED_KICAD_VERSION}"[-+.]*) ;;
  *)
    echo "ERROR: KiCad version mismatch: expected ${EXPECTED_KICAD_VERSION}, got ${ACTUAL_KICAD_VERSION}" >&2
    exit 1
    ;;
esac

if [[ -x "/opt/venv/bin/python" ]]; then
  PYTHON_BIN="/opt/venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
else
  echo "ERROR: python interpreter not found." >&2
  exit 1
fi

TARGETS=("tests/test_return_path.py" "tests/test_return_path_calibration.py")

WORK_TMP="$(mktemp -d "${TMPDIR:-/tmp}/copperloop-kicad-smoke.XXXXXX")"
trap 'rm -rf "${WORK_TMP}"' EXIT
JUNIT_XML="${WORK_TMP}/junit.xml"
PYTEST_CACHE="${WORK_TMP}/pytest_cache"

echo "Running KiCad physical smoke tests: ${TARGETS[*]}"
"${PYTHON_BIN}" -m pytest -v -rs \
  -o "cache_dir=${PYTEST_CACHE}" \
  --junitxml="${JUNIT_XML}" \
  "${TARGETS[@]}" "$@"

# Fail closed if any test was skipped or if any required physical return-path test did not execute.
"${PYTHON_BIN}" - "${JUNIT_XML}" <<'PY'
import sys
import xml.etree.ElementTree as ET

required = {
    "test_fresh_grade_does_not_trust_cache_or_plane_edits",
    "test_feedback_and_budget_are_live_without_a_network",
    "test_board_submission_across_independent_exports",
    "test_r06_self_crossing_four_times_is_unmeasurable",
    "test_r01_straight_four_times_counts_projection_gaps",
    "test_calibration_physical_and_offline_tamper_rejection",
}
root = ET.parse(sys.argv[1]).getroot()
cases = root.findall(".//testcase")
if any(item.find(tag) is not None for item in cases for tag in ("skipped", "error", "failure")):
    sys.exit("KiCad CI requires all selected tests to pass without skips.")
missing = required - {item.attrib["name"].split("[")[0] for item in cases}
if missing:
    sys.exit(f"Missing required physical tests: {sorted(missing)}")
print(f"KiCad verification passed for {len(cases)} tests with no skips.")
PY
