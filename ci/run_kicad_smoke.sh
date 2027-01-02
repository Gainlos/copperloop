#!/usr/bin/env bash
set -euo pipefail

# Shared local/CI entrypoint for the KiCad 10 physical return-path smoke gate.
# Fails closed if kicad-cli is missing, version does not match, or any test skips.

EXPECTED_KICAD_VERSION="${KICAD_EXPECTED_VERSION:-10.0.8}"

# Ensure no LLM/API credentials are present during offline physical verification.
unset OPENAI_API_KEY ANTHROPIC_API_KEY DEEPSEEK_API_KEY GEMINI_API_KEY OPENROUTER_API_KEY

# Ensure KiCad and pytest have writable config/cache directories even if /app is read-only.
WORK_TMP="$(mktemp -d "${TMPDIR:-/tmp}/copperloop-kicad-smoke.XXXXXX")"
trap 'rm -rf "${WORK_TMP}"' EXIT
export XDG_CONFIG_HOME="$WORK_TMP/config"
export XDG_CACHE_HOME="$WORK_TMP/cache"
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

if ! command -v ngspice >/dev/null 2>&1; then
  echo "ERROR: the circuit gate requires ngspice 44.2." >&2
  exit 1
fi
TARGETS=("tests/test_sheetdc_native.py" "tests/test_chord_native.py" "tests/test_chord_spice.py" "tests/test_chord_symbols.py" "tests/test_reprobe_instrument.py" "tests/test_comparator_native.py" "tests/test_comparator_simulation.py" "tests/test_sampling_native.py" "tests/test_sampling_switch.py" "tests/test_multiplex_native.py" "tests/test_multiplex_spice.py" "tests/test_transferlab_spice.py" "tests/test_extension_electrical.py" "tests/test_filterbench_electrical.py" "tests/test_intervention.py" "tests/test_intake.py" "tests/test_engineering.py" "tests/test_revision.py" "tests/test_adjudication_native.py" "tests/test_workbench.py" "tests/test_blind_native.py" "tests/test_return_path.py" "tests/test_return_path_calibration.py"
         "tests/test_circuit_native.py" "tests/test_corpus_screen.py" "tests/test_assembly_native.py"
         "tests/test_sense_native.py" "tests/test_receivers_native.py" "tests/test_inspection_native.py"
         "tests/test_design_native.py" "tests/test_controller_native.py" "tests/test_indicator_native.py"
         "tests/test_fabrication_native.py" "tests/test_expansion_native.py" "tests/test_replacement_native.py")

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
    "test_native_chord_measurement",
    "test_53_isolated_contacts_and_a_ghost",
    "test_real_solver_cases_and_audit",
    "test_partial_trace_is_never_confirmed",
    "test_native_active_replacement",
    "test_native_trajectories_and_false_predictions",
    "test_native_rom_and_sampling",
    "test_native_previous_convergence_failures",
    "test_switched_acquisition_native",
    "test_native_multiplex_physical_controls",
    "test_native_multiplex_readback_and_decoder",
    "test_native_multiplex_electrical_rejection",
    "test_real_waveforms_and_dc_can_confirm_a_failing_design",
    "test_tran_interruption_preserves_real_dc_only",
    "test_real_switch_transients_and_independent_dc_with_offline_reduction",
    "test_second_phase_interruption_preserves_valid_static_evidence",
    "test_measured_corners_vs_external_first_order_solution_and_receipt",
    "test_native_series_capacitors_and_separate_negative_controls",
    "test_spice_44_2_measures_and_reaudits_all_corners",
    "test_native_locally_bridge_without_overwriting_bend",
    "test_native_screen_on_development_project",
    "test_native_controlled_rail_revision",
    "test_native_k01_preserves_projects_and_rejects_swaps",
    "test_native_reject_wrong_compilation",
    "test_t00_native_revision_roundtrip",
    "test_real_physical_controls",
    "test_replay_rejects_forged_evidence_and_edited_source",
    "test_native_independent_ac_controls",
    "test_native_public_three_port_baselines_preserve_connectivity",
    "test_native_agent_delivery_and_open",
    "test_native_blind_qualification_on_public_bridge",
    "test_native_controller_isolation_and_trace",
    "test_native_three_lot_witness_and_changed_land",
    "test_native_one_backward_diode_does_not_block_others",
    "test_saved_board_bytes_stable_on_repeated_export",
    "test_native_supply_diagnostic_and_nearest_miss",
    "test_blank_board_synthesis_and_isolated_faults",
    "test_native_changed_schematic_or_bom_prevents_delivery",
    "test_external_mcp_recovery_with_fresh_native_grades",
    "test_real_project_warning_preservation_and_independent_gates",
    "test_real_terminal_extraction_and_cross_brief_controls",
    "test_project_identity_covers_schematic_drift",
    "test_native_delivery_every_gate_and_rebuilt_libraries",
    "test_native_saved_board_passes_but_schematic_disagrees",
    "test_native_bom_only_failure_does_not_erase_measured_behavior",
    "test_native_two_distinct_witnesses_and_drc_clean_noop",
    "test_native_nominal_only_false_accept_and_reaudit",
    "test_native_open_and_structural_tamper",
    "test_native_freshly_extracted_board_cannot_be_swapped",
    "test_native_sheetdc_open_width_and_tamper",
    "test_native_sheetfem_coupon",
    "test_native_fixture_has_no_reference",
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
