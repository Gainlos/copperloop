"""Two independent sites per board and isolated negative controls, all on the same briefs."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from ..functional.grade import engines, write_json
from . import electrical, grade, layout, physical
from .spec import ORDERS, PROTOCOL, D

ARMS = ("unchanged", "one_k", "joint", "alternate")
FAULTS = ("open", "crossed", "reverse", "supply", "margin", "short_current")


def plan():
    return dict(
        protocol=PROTOCOL,
        models=0,
        submissions=1,
        projects={k: o.project.source["digest"] for k, o in ORDERS.items()},
        trials=[
            dict(task=k, arm=arm, control=arm in ARMS) for k in ORDERS for arm in ARMS + FAULTS
        ],
    )


def proposals(order, snapshot):
    sites, count = layout.search(snapshot, order.rail)
    if len(sites) < 2:
        raise ValueError("Two placements required")
    options = electrical.select(order)
    if len(options) < 2:
        raise ValueError("Insufficient catalogue")

    def candidate(index):
        _, _, led, resistor = options[index]
        return dict(sites[index]["proposal"], resistor=resistor, led=led, reverse=False)

    primary = candidate(0)
    gap = deepcopy(primary)
    gap["paths"][1] = []
    backwards = deepcopy(primary)
    backwards["reverse"] = True
    diode = backwards["place"][D]
    diode[2] = {"N": "S", "E": "W", "S": "N", "W": "E"}[diode[2]]
    voltage = order.volts
    fault_limit = ("AMBER", "1.5k") if voltage == 5 else ("RED", "750R")
    margin = "2.4k" if voltage == 5 else "1.1k"
    data = dict(
        unchanged={},
        one_k=dict(primary, resistor="1k", led="RED"),
        joint=primary,
        alternate=candidate(1),
        open=gap,
        crossed=dict(primary, reverse=True),
        reverse=backwards,
        supply=dict(primary, led="RED-TRAY"),
        margin=dict(primary, resistor=margin, led="RED"),
        short_current=dict(primary, resistor=fault_limit[1], led=fault_limit[0]),
    )
    return data, dict(
        options=len(options), examined=[s["examined"] for s in sites], generated=count
    )


def run(demos, out, workers):
    if any(
        out.resolve().is_relative_to((demos / b.project.family).resolve()) for b in ORDERS.values()
    ):
        raise ValueError("Choose a separate directory")
    versions = engines()
    study = plan()
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "plan.json", dict(**study, engines=versions))

    def project(order):
        folder = out / order.key
        folder.mkdir()
        try:
            prepared = physical.start(order, demos, folder / "pristine")
            data, meta = proposals(order, prepared[2])
            write_json(folder / "search.json", meta)
            failed = False
            for arm, d in data.items():
                case = folder / arm
                case.mkdir()
                write_json(case / "patch.json", d)
                report = grade.evaluate(
                    order,
                    demos,
                    case / "patch.json",
                    case / "evidence",
                    prepared=prepared,
                    versions=versions,
                )
                print(
                    f"{order.key} {arm} {report['status']} {report.get('reason', '')}", flush=True
                )
                failed |= report["status"] == "runtime_error"
            return failed
        except (OSError, RuntimeError, KeyError, IndexError, ValueError, TypeError) as exc:
            write_json(folder / "runtime.json", dict(reason=type(exc).__name__))
            return True

    with ThreadPoolExecutor(max_workers=workers) as pool:
        failed = list(pool.map(project, ORDERS.values()))
    return 2 if any(failed) else 0
