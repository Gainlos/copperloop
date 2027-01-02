"""Join the first replayed session with its saved part list and endpoint margins."""

from ..docking.contract import pin
from ..stresstest import meter, study
from ..transferlab.contract import need
from . import service


def examples(spec, sessions, result):
    need(result["repeated"] == len(service.KEYS) * len(service.METHODS), "unpaired")
    rows = []
    for key in service.KEYS:
        case = spec["inputs"][key]["case"]
        family = case[0]
        is_lever = family == "lever"
        methods = {}
        for arm in service.METHODS:
            name = key + "-" + arm
            trial = sessions[0][name]
            saved = trial["delivery"]
            values = saved["case"][2] if saved else None
            steps = []
            for row in trial["ledger"][1:-1]:
                levels = row["args"]["levels"]
                margins = row["reply"]["margins"]
                steps.append(
                    dict(
                        parts=list(service.cases.parts(family, levels)),
                        point=row["args"]["point"],
                        margins=margins,
                        failed=[i for i, v in enumerate(margins) if v < 0],
                    )
                )
            status = result["reports"][0][name]["status"]
            methods[arm] = dict(
                status=status,
                output=values,
                hash=pin(saved["files"]) if saved else None,
                steps=steps,
                final=service.cases.terminal(case, values) if saved else None,
            )
        rows.append(
            dict(
                key=key,
                labels=list(study.LABELS[family]),
                axes=list(meter.LEVER_AXES if is_lever else meter.HUB_AXES),
                refs=["R1", "R4", "R6"] if is_lever else list(service.cases.hub.PADS),
                initial=list(case[2]),
                methods=methods,
            )
        )
    return rows
