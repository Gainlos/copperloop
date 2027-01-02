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
"$cli" --version | grep -Fx 'copperloop 1.18.8'
"$cli" adjudicate check "$root/docs/evaluation/v36" > independent.json
"$cli" workbench fixtures --out physical-fixtures
test -s physical-fixtures/open/design.json
"$cli" change check "$root/docs/evaluation/v37" > changes.json
"$cli" change report "$root/docs/evaluation/v37" --out changes.html > rendered.json
cmp changes.json rendered.json
test -s changes.html
"$cli" intake check "$root/docs/evaluation/v38" > intake.json
"$cli" pool check "$root/docs/evaluation/v39" > pool.json
"$cli" repair check "$root/docs/evaluation/v40" > repair.json
"$cli" repair report "$root/docs/evaluation/v40" --out repair.html > repair-view.json
cmp repair.json repair-view.json
test -s repair.html
"$cli" ensemble check "$root/docs/evaluation/v70" > joint.json
"$cli" ensemble report "$root/docs/evaluation/v70" --out joint.html > joint-view.json
cmp joint.json joint-view.json
test -s joint.html
"$cli" ensemble export "$root/docs/evaluation/v70" M5 --out joint-board > m5.json
"$cli" ensemble verify "$root/docs/evaluation/v70" M5 joint-board > m5-check.json
cmp m5.json m5-check.json
"$cli" marginboard check "$root/docs/evaluation/v115" > marginboard.json
"$cli" marginaudit check "$root/docs/evaluation/v114" > marginaudit.json
"$cli" reserveaudit check "$root/docs/evaluation/v113" > reserveaudit.json
"$cli" reserveplan check "$root/docs/evaluation/v112" > reserveplan.json
"$cli" routeplan check "$root/docs/evaluation/v111" > routeplan.json
"$cli" coppercost check "$root/docs/evaluation/v110" > coppercost.json
"$cli" stockplan check "$root/docs/evaluation/v109" > stockplan.json
"$cli" stockaudit check "$root/docs/evaluation/v108" > stockaudit.json
"$cli" netdelivery check "$root/docs/evaluation/v107" > netdelivery.json
"$cli" netsearch check "$root/docs/evaluation/v106" > netsearch.json
"$cli" netboard check "$root/docs/evaluation/v105" > netboard.json
"$cli" netwindow check "$root/docs/evaluation/v104" > netwindow.json
"$cli" orderaudit check "$root/docs/evaluation/v103" > orderaudit.json
"$cli" fieldrepair check "$root/docs/evaluation/v102" > fieldrepair.json
"$cli" testrepair check "$root/docs/evaluation/v101" > testrepair.json
"$cli" probework check "$root/docs/evaluation/v100" > probework.json
"$cli" stresstest check "$root/docs/evaluation/v99" > stresstest.json
"$cli" velotrial check "$root/docs/evaluation/v98" > velotrial.json
"$cli" veloboard check "$root/docs/evaluation/v97" > veloboard.json
"$cli" railbench check "$root/docs/evaluation/v96" > railbench.json
"$cli" surgelab check "$root/docs/evaluation/v95" > surgelab.json
"$cli" holdbench check "$root/docs/evaluation/v94" > holdbench.json
"$cli" holdbench report "$root/docs/evaluation/v94" --out hold.html > hold-report.json
cmp holdbench.json hold-report.json
test -s hold.html
"$cli" lampbench check "$root/docs/evaluation/v93" > lampbench.json
"$cli" lightlab check "$root/docs/evaluation/v92" > lightlab.json
"$cli" orderlab summary "$root/docs/evaluation/v91" > orderlab.json
"$cli" orderlab inspect "$root/docs/evaluation/v91" lcg 13 > seed.json
"$cli" crossmeter report "$root/docs/evaluation/v90" --out transfer-search.html > crossmeter.json
test -s transfer-search.html
"$cli" leverboard check "$root/docs/evaluation/v89" > leverboard.json
"$cli" leverboard inspect "$root/docs/evaluation/v89" 2 > probe-board.json
"$cli" leverlab check "$root/docs/evaluation/v88" > leverlab.json
"$cli" leverlab inspect "$root/docs/evaluation/v88" 2230 22000 6040 > excess.json
"$cli" blindprobe check "$root/docs/evaluation/v87" > blindprobe.json
"$cli" blindprobe inspect "$root/docs/evaluation/v87" B05 linear > probe-ledger.json
"$cli" serviceplan check "$root/docs/evaluation/v86" > serviceplan.json
"$cli" serviceplan report "$root/docs/evaluation/v86" --out serviceplan.html > service-view.json
cmp serviceplan.json service-view.json
test -s serviceplan.html
"$cli" servicebench check "$root/docs/evaluation/v85" > servicebench.json
"$cli" servicebench inspect "$root/docs/evaluation/v85" B02 > stock.json
"$cli" interlock check "$root/docs/evaluation/v84" > interlock.json
"$cli" interlock inspect "$root/docs/evaluation/v84" stuck-150 --start 700 > pulse.json
"$cli" biaslab check "$root/docs/evaluation/v83" > biaslab.json
"$cli" biaslab inspect "$root/docs/evaluation/v83" 6 > biaslab-case.json
"$cli" hubtrial check "$root/docs/evaluation/v82" > hub-trial.json
"$cli" hubtrial report "$root/docs/evaluation/v82" --out dock-hub.html > trial-view.json
"$cli" hubeco check "$root/docs/evaluation/v81" > hubeco.json
"$cli" hubeco window "$root/docs/evaluation/v81" > bias.json
"$cli" hub check "$root/docs/evaluation/v80" > hub.json
"$cli" hub inspect "$root/docs/evaluation/v80" scanner-rearm --period earlier > hub-old.json
"$cli" wirelab check "$root/docs/evaluation/v79" > wire.json
"$cli" wirelab inspect "$root/docs/evaluation/v79" P06 feedback > wire-review.json
"$cli" wirelab report "$root/docs/evaluation/v79" --out wire.html > wire-view.json
cmp wire.json wire-view.json
test -s wire.html
"$cli" rewire check "$root/docs/evaluation/v78" > dispatch.json
"$cli" rewire inspect "$root/docs/evaluation/v78" P06 > bound.json
"$cli" sheetfem check "$root/docs/evaluation/v77" > mesh.json
"$cli" sheetfem report "$root/docs/evaluation/v77" --out mesh.html > mesh-view.json
cmp mesh.json mesh-view.json
test -s mesh.html
"$cli" sheetdc check "$root/docs/evaluation/v76" > sheet.json
"$cli" sheetdc report "$root/docs/evaluation/v76" --out sheet.html > sheet-view.json
cmp sheet.json sheet-view.json
test -s sheet.html
"$cli" sheetdc inspect "$root/docs/evaluation/v76" far_high > sheet-ex.json
"$cli" disclosure check "$root/docs/evaluation/v75" > disclosure.json
test -s disclosure.json
"$cli" dockeco check "$root/docs/evaluation/v74" > cap.json
"$cli" dockeco report "$root/docs/evaluation/v74" --out cap.html > cap-view.json
cmp cap.json cap-view.json
test -s cap.html
"$cli" dockeco inspect "$root/docs/evaluation/v74" --batch 1 > cap-trial.json
"$cli" dockeco bias "$root/docs/evaluation/v74" > cap-bias.json
"$cli" dockdiag check "$root/docs/evaluation/v73" > paths.json
"$cli" dockdiag report "$root/docs/evaluation/v73" --out paths.html > paths-view.json
cmp paths.json paths-view.json
test -s paths.html
"$cli" dockdiag step "$root/docs/evaluation/v73" --delay 20 > step.json
"$cli" dockdiag clock "$root/docs/evaluation/v73" --stable-us 2350 > timing.json
"$cli" dock check "$root/docs/evaluation/v72" > dock.json
"$cli" dock report "$root/docs/evaluation/v72" --out dock.html > dock-view.json
cmp dock.json dock-view.json
test -s dock.html
"$cli" dock inspect "$root/docs/evaluation/v72" --batch 1 > dock-first.json
"$cli" panel check "$root/docs/evaluation/v71" > preflight.json
"$cli" panel report "$root/docs/evaluation/v71" --out probes.html > probes.json
cmp preflight.json probes.json
test -s probes.html
"$cli" panel recover joint-board > m5-party.json
"$cli" panel render M5 m5-party.json --out reconstructed > panel-build.json
"$cli" panel preview M5 reconstructed > panel-receive.json
cmp panel-build.json panel-receive.json
diff -r joint-board reconstructed
"$cli" chord check "$root/docs/evaluation/v69" > chord.json
"$cli" chord report "$root/docs/evaluation/v69" --out chord.html > chord-view.json
cmp chord.json chord-view.json
test -s chord.html
"$cli" chord export "$root/docs/evaluation/v69" 01 --out chord > panel.json
"$cli" chord verify "$root/docs/evaluation/v69" 01 chord > verify-panel.json
cmp panel.json verify-panel.json
test -s chord/chord_decode.h
"$cli" orders check "$root/docs/evaluation/v68" > desk.json
"$cli" orders report "$root/docs/evaluation/v68" --out orders.html > orders-view.json
cmp desk.json orders-view.json
test -s orders.html
"$cli" orders init customer.db --scope both --station left --permit deny > user.json
"$cli" orders propose customer.db > review.json
grep -q '"action": "review"' review.json
"$cli" orders amend customer.db permit allow --epoch 1 > changed.json
"$cli" orders propose customer.db > split.json
grep -q '"action": "split"' split.json
"$cli" orders withdraw customer.db --epoch 2 > withdraw.json
"$cli" amendments check "$root/docs/evaluation/v67" > amendments.json
"$cli" amendments report "$root/docs/evaluation/v67" --out revision-log.html > revision-log.json
cmp amendments.json revision-log.json
test -s revision-log.html
"$cli" amendments inspect "$root/docs/evaluation/v67" P8b > revocation.json
"$cli" dispatch check "$root/docs/evaluation/v66" > dispatch.json
"$cli" dispatch report "$root/docs/evaluation/v66" --out dispatch.html > dispatch-view.json
cmp dispatch.json dispatch-view.json
test -s dispatch.html
"$cli" dispatch export "$root/docs/evaluation/v66" W8 --out stations > delivery.json
"$cli" dispatch verify "$root/docs/evaluation/v66" W8 stations > copy.json
cmp delivery.json copy.json
"$cli" adoption check "$root/docs/evaluation/v65" > adoption.json
"$cli" adoption inspect "$root/docs/evaluation/v65" combined > joint-revision.json
"$cli" reprobe check "$root/docs/evaluation/v64" > reprobe.json
"$cli" reprobe report "$root/docs/evaluation/v64" --out probe.html > probe.json
cmp probe.json reprobe.json
test -s probe.html
"$cli" reprobe inspect "$root/docs/evaluation/v64" PWR10-cc-3 --arm guarded > probe-job.json
"$cli" portability check "$root/docs/evaluation/v63" > portability.json
"$cli" portability report "$root/docs/evaluation/v63" --out controls.html > controls.json
cmp portability.json controls.json
test -s controls.html
"$cli" portability inspect "$root/docs/evaluation/v63" rf-dock-v0.1-design > output.json
"$cli" portability diff "$root/docs/evaluation/v63" "$root/docs/evaluation/external/first-three.json" > delta.json
"$cli" comparator check "$root/docs/evaluation/v62" > comparator.json
"$cli" comparator report "$root/docs/evaluation/v62" --out comparator.html > active.json
cmp active.json comparator.json
test -s comparator.html
"$cli" comparator build C5 --out monitor-c5 > comparator-build.json
test -s monitor-c5/project/comparator.kicad_pcb
"$cli" sampling check "$root/docs/evaluation/v61" > sampled.json
"$cli" sampling report "$root/docs/evaluation/v61" --out sampler.html > sampler.json
cmp sampled.json sampler.json
test -s sampler.html
"$cli" sampling build S3 --out sampler > built.json
cmp sampler/A/sampler.hex sampler/B/sampler.hex
"$cli" monitor check "$root/docs/evaluation/v60" > monitor.json
"$cli" monitor demo T06 --out proposed > proposal.json
receipt=$("$tmp/venv/bin/python" -c 'import json; print(json.load(open("proposal.json"))["receipt"])')
"$cli" monitor review proposed --receipt "$receipt" --out revision.html > proposed-review.json
test -s revision.html
"$cli" evidence check "$root/docs/evaluation" > evidence.json
"$cli" evidence report "$root/docs/evaluation" --out evidence.html > evidence-report.json
cmp evidence.json evidence-report.json
test -s evidence.html
"$cli" multiplex check "$root/docs/evaluation/v58" > multiplex.json
"$cli" multiplex report "$root/docs/evaluation/v58" --out multiplex.html > multiplex-report.json
cmp multiplex.json multiplex-report.json
test -s multiplex.html
"$cli" anchoring check "$root/docs/evaluation/v57" > contacts.json
"$cli" concordance check pairs "$root/docs/evaluation/v54" > pair-proof.json
"$cli" concordance check ground "$root/docs/evaluation/v56" > ground-proof.json
"$cli" secondread check "$root/docs/evaluation/v53" > secondread.json
"$cli" revise check "$root/docs/evaluation/v52" > revisionlab.json
"$cli" fieldwork check "$root/docs/evaluation/v51" > fieldwork.json
"$cli" fieldwork report "$root/docs/evaluation/v51" --out fieldwork.html > fieldwork-report.json
cmp fieldwork.json fieldwork-report.json
test -s fieldwork.html
"$cli" lineage check "$root/docs/evaluation/v49" > lineage.json
"$cli" lineage isolation "$root/docs/evaluation/v50" > isolation.json
"$cli" recover check "$root/docs/evaluation/v48" > recovery.json
"$cli" transfer interim "$root/docs/evaluation/v46" > interim.json
"$cli" transfer check "$root/docs/evaluation/v47" > transfer.json
"$cli" transfer report "$root/docs/evaluation/v47" --out transfer.html > transfer-report.json
cmp transfer.json transfer-report.json
test -s transfer.html
"$cli" transfer incident "$root/docs/evaluation/v45" > incident.json
"$cli" contrast check "$root/docs/evaluation/v44" > contrast.json
"$cli" contrast report "$root/docs/evaluation/v44" --out contrast.html > contrast-rendered.json
cmp contrast.json contrast-rendered.json
test -s contrast.html
"$cli" studio check "$root/docs/evaluation/v43" > studio.json
"$cli" studio plan > studio-plan.json
"$cli" extend check "$root/docs/evaluation/v42" > extension.json
"$cli" extend report "$root/docs/evaluation/v42" --out extension.html > extension-report.json
test -s extension.html
"$cli" filter check "$root/docs/evaluation/v41" > filter.json
"$cli" filter select "$root/docs/evaluation/v41" > filter-selection.json
cohort="$root/docs/evaluation/v34"
product_lock="$root/docs/evaluation/v33/lock.json"
"$cli" cohort check "$cohort" --lock "$product_lock" > cohort.json
"$cli" cohort report "$cohort" --lock "$product_lock" --out study.html > study.json
cmp cohort.json study.json
test -s study.html
budget="$root/docs/evaluation/v35"
"$cli" budget check "$budget" --lock "$product_lock" > budget.json
"$cli" budget report "$budget" --lock "$product_lock" --out budgets.html > budgets.json
cmp budget.json budgets.json
test -s budgets.html
"$cli" blind dev --out public-product
"$cli" blind prompt public-product > public-prompt.txt
"$cli" blind baseline public-product search --out products
"$cli" blind answer public-product --out answer < "$root/docs/evaluation/v33/demo/design.json"
diff -r answer "$root/docs/evaluation/v33/demo"
"$cli" circuit check "$root/docs/evaluation/v12/calibration-v2" > calibrated.json
"$cli" circuit export F02 --out circuit
"$cli" assembly export F04 --out assembly
"$cli" harbor assembly F04 --out bundle
"$cli" suite report "$root/docs/evaluation" --out benchmark.html > benchmark.json
"$cli" suite check-boundary "$root/docs/evaluation/v26/controls" > boundary.json
"$cli" replacement check "$root/docs/evaluation/v25/controls" > supply.json
"$cli" experiment check-readback "$root/docs/evaluation/v28/controls" > checks.json
"$cli" fabrication check "$root/docs/evaluation/v30/controls" > fabrication.json
"$cli" experiment check "$root/docs/evaluation/v24/paired" > repeated.json
"$cli" suite check-review "$root/docs/evaluation/v22/controls" > overlap.json
"$cli" suite check-policies "$root/docs/evaluation/v21/controls" > policies.json
"$cli" suite check "$root/docs/evaluation/v20/controls" > suite-check.json
"$cli" suite pack --track circuit --out set --verifier-image local:test
"$cli" suite verify set --track circuit --verifier-image local:test
"$cli" expansion export P01 --out expansion
"$cli" change propose expansion --out suggested-rail
test -s suggested-rail/patch.json
"$cli" expansion check "$root/docs/evaluation/v23/controls" > expansion-check.json
"$cli" indicator check "$root/docs/evaluation/v19/controls" > indicator-check.json
"$cli" firmware export W01 --out controller
"$cli" firmware report "$root/docs/evaluation/v18/controls" --out controller.html > controller-check.json
"$cli" design export D04 --out blank
"$cli" design check "$root/docs/evaluation/v16/controls" > design-check.json
"$cli" inspect report "$root/docs/evaluation/v15/controls" --out sessions.html > inspection.json
"$cli" receivers check "$root/docs/evaluation/v14/controls" > receiver-check.json
"$cli" sense check "$root/docs/evaluation/v13/validation" > paired-sense.json
"$cli" eval schema > schema.json
"$cli" eval check "$root/docs/evaluation/v1/controls.json" > coverage.json
"$cli" eval report "$root/docs/evaluation/v1/controls.json" --out controls.html
"$cli" eval plan --profile paired --case H2 --out local
"$cli" eval diagnose "$root/docs/eco/study/summary.json" --out eco
"$cli" eval diagnose "$root/docs/evaluation/v1/h2.json" --out h2
audit="$root/docs/evaluation/v093/audit.json"
"$cli" eval audit-diff "$audit" "$audit" --out audit
"$tmp/venv/bin/python" - <<'PY'
import json
from pathlib import Path

import copperloop
from jsonschema import Draft202012Validator

assert json.loads(Path("calibrated.json").read_bytes())["probes"] == 115920
assert Path("circuit/submission.kicad_pcb").is_file()
assert Path("assembly/submission.kicad_sch").is_file()
assert Path("bundle/tests/test.sh").is_file() and not Path("bundle/solution").exists()
assert json.loads(Path("benchmark.json").read_bytes())["requirements"] == 1276
assert "__BENCHMARK_DATA__" not in Path("benchmark.html").read_text(encoding="utf-8")
assert json.loads(Path("boundary.json").read_bytes())["native_passes"] == 21
assert json.loads(Path("supply.json").read_bytes())["measurements"] == 646
assert json.loads(Path("repeated.json").read_bytes())["observed"] == 24
assert json.loads(Path("overlap.json").read_bytes())["after"]["correct"] == 65
assert json.loads(Path("checks.json").read_bytes())["arms"]["respond"]["recovered"] == 3
assert json.loads(Path("fabrication.json").read_bytes())["plotted"] == 44
assert json.loads(Path("policies.json").read_bytes())["primary"]["observed"] == 12
assert json.loads(Path("suite-check.json").read_bytes())["trials"] == 46
assert json.loads(Path("expansion-check.json").read_bytes())["probes"] == 31720
assert Path("expansion/interface.svg").is_file()
assert json.loads(Path("indicator-check.json").read_bytes())["measurements"] == 399
assert Path("controller/firmware.hex").is_file()
assert json.loads(Path("controller-check.json").read_bytes())["control_ticks"] == 71680
assert "__CONTROLLER_DATA__" not in Path("controller.html").read_text(encoding="utf-8")
assert Path("blank/instruction.md").is_file() and not json.loads(Path("blank/design.json").read_bytes())["bom"]
assert json.loads(Path("design-check.json").read_bytes())["probes"] == 530
assert json.loads(Path("inspection.json").read_bytes())["native_submissions"] == 36
assert "__SESSION_DATA__" not in Path("sessions.html").read_text(encoding="utf-8")
assert json.loads(Path("receiver-check.json").read_bytes())["probes"] == 6672
assert json.loads(Path("paired-sense.json").read_bytes())["probes"] == 7938
assert Path(copperloop.__file__).resolve().is_relative_to(Path("venv").resolve())
Draft202012Validator.check_schema(json.loads(Path("schema.json").read_bytes()))
overview = json.loads(Path("coverage.json").read_bytes())["overview"]
assert overview["observed"] == 36 and overview["complete"]
assert not json.loads(Path("local/plan.json").read_bytes())["models"]
assert "__EVAL_DATA__" not in Path("controls.html").read_text(encoding="utf-8")
for name in ("eco", "h2", "audit"):
    data = json.loads(Path(name, "evidence.json").read_bytes())
    assert data["format"] == "copperloop-diagnosis-1"
    assert data["entries"] and "__EVIDENCE_JSON__" not in Path(name,"index.html").read_text(encoding="utf-8")
PY
